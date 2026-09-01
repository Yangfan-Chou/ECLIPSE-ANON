#!/usr/bin/env python3
"""
MCP Tool参数回源爬取脚本 v5
- 递归搜索仓库所有代码文件
- 支持多分支尝试
- 增量模式（保留已成功提取的参数）
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))


import json, os, re, time, urllib.request, urllib.parse, urllib.error
from collections import defaultdict

TOOLS_JSON = f"{ECLIPSE_ROOT}/toolkit/tools_extracted.json"
PROGRESS_FILE = f"{ECLIPSE_ROOT}/toolkit/crawl_progress_v5.json"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "YOUR_GITHUB_TOKEN")

stats = {
    "total_repos": 0, "total_tools": 0,
    "processed_repos": 0, "matched_tools": 0,
    "failed_repos": 0, "skipped_repos": 0,
    "start_time": time.time(),
    "repo_results": {}
}

def github_api(url, retries=3):
    headers = {
        "Authorization": f"token {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "MCP-Tool-Crawler/1.0"
    }
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            if e.code == 403:
                reset = e.headers.get('X-RateLimit-Reset')
                wait = int(reset) - int(time.time()) + 5 if reset else 60
                print(f"[WARN] Rate limited. Waiting {wait}s...")
                time.sleep(min(wait, 60))
            elif e.code == 404:
                return None
            else:
                if attempt < retries - 1: time.sleep(2 * (attempt + 1))
        except Exception:
            if attempt < retries - 1: time.sleep(2 ** attempt)
    return None

def get_branches(owner, repo):
    """获取所有分支"""
    branches = []
    page = 1
    while True:
        data = github_api(f"https://api.github.com/repos/{owner}/{repo}/branches?per_page=100&page={page}")
        if not data: break
        branches.extend([b['name'] for b in data])
        if len(data) < 100: break
        page += 1
    return branches

def get_default_branch(owner, repo):
    data = github_api(f"https://api.github.com/repos/{owner}/{repo}")
    return data.get("default_branch", "main") if data else "main"

def get_file_content(owner, repo, branch, file_path):
    import base64
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{urllib.parse.quote(file_path)}?ref={branch}"
    data = github_api(url)
    if data and "content" in data:
        return base64.b64decode(data["content"]).decode('utf-8', errors='ignore')
    return None

def list_tree(owner, repo, branch, path=""):
    """列出目录内容"""
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{urllib.parse.quote(path)}?ref={branch}"
    return github_api(url) or []

def collect_all_source_files(owner, repo, branch, max_files=200, max_depth=8):
    """递归收集所有源文件"""
    source_files = []
    seen = set()
    queue = [("", 0)]

    exts = {'py', 'ts', 'tsx', 'js', 'jsx', 'mjs', 'mts', 'cjs', 'cts'}

    while queue and len(source_files) < max_files:
        current_path, depth = queue.pop(0)
        if depth > max_depth:
            continue

        try:
            items = list_tree(owner, repo, branch, current_path)
            if not isinstance(items, list):
                continue

            for item in items:
                item_path = item.get("path", "")
                item_type = item.get("type", "")

                if item_type == "file":
                    name = item.get("name", "")
                    ext = name.rsplit('.', 1)[-1] if '.' in name else ''
                    if ext in exts and item_path not in seen:
                        seen.add(item_path)
                        source_files.append({"path": item_path, "ext": ext})

                elif item_type == "dir":
                    name = item.get("name", "")
                    skip_dirs = {'.git', 'node_modules', '.next', 'dist', 'build', 'coverage',
                                 '__pycache__', '.venv', 'venv', 'vendor', '.yarn', '.pnpm',
                                 'thumbnail', 'assets', 'static', 'public', '.github', '.vscode'}
                    if name not in skip_dirs and not name.startswith('.'):
                        queue.append((item_path, depth + 1))
        except Exception:
            continue

    return source_files

def parse_zod_body(body):
    """解析Zod schema体中的所有字段"""
    params = []
    pos = 0
    while pos < len(body):
        m = re.search(r'(\w+)\s*:\s*z\.(\w+)', body[pos:])
        if not m:
            break
        pname, ptype = m.group(1), m.group(2)
        rest_start = pos + m.end()
        rest = body[rest_start:rest_start+500]
        param = {"name": pname, "type": map_zod_type(ptype)}
        param["required"] = ('.optional()' not in rest[:100] and
                             '.nullish()' not in rest[:100] and
                             '.default(' not in rest[:100])
        dm = re.search(r'\.describe\s*\(\s*[\'"]([^\'"]*)[\'"]', rest)
        if dm:
            param["description"] = dm.group(1)
        dfm = re.search(r'\.default\s*\(\s*([^)]+)\s*\)', rest)
        if dfm:
            param["default"] = dfm.group(1).strip()
        params.append(param)
        pos = rest_start
    return params

def map_zod_type(zt):
    return {
        'string': 'string', 'number': 'number', 'integer': 'integer',
        'boolean': 'boolean', 'array': 'array', 'object': 'object',
        'date': 'string', 'bigint': 'integer', 'enum': 'string',
        'literal': 'string', 'union': 'any', 'any': 'any',
        'unknown': 'any', 'void': 'null', 'undefined': 'null',
        'nan': 'number', 'symbol': 'string', 'buffer': 'string',
        'nan': 'number', 'record': 'object', 'map': 'object',
    }.get(zt.lower(), zt)

def parse_py_args(args_str):
    """解析Python函数参数"""
    params = []
    if not args_str.strip():
        return params
    args_str = re.sub(r'\bself\b,?\s*', '', args_str).strip().rstrip(',')
    if not args_str:
        return params
    args = []
    depth, current = 0, ""
    for c in args_str:
        if c in '([{<': depth += 1; current += c
        elif c in ')]}>': depth -= 1; current += c
        elif c == ',' and depth == 0:
            if current.strip(): args.append(current.strip())
            current = ""
        else: current += c
    if current.strip(): args.append(current.strip())
    for arg in args:
        m = re.match(r'(\w+)\s*:\s*(\w+)\s*(?:=\s*(.+))?$', arg.strip())
        if m:
            name, ptype, default = m.groups()
            p = {"name": name, "type": ptype, "required": default is None}
            if default: p["default"] = default.strip()
        else:
            m = re.match(r'(\w+)\s*=\s*(.+)', arg.strip())
            if m:
                p = {"name": m.group(1), "type": "any", "required": False, "default": m.group(2).strip()}
            else:
                m = re.match(r'(\w+)', arg.strip())
                if m:
                    p = {"name": m.group(1), "type": "any", "required": True}
                else:
                    continue
        params.append(p)
    return params

def extract_tools_from_ts(content):
    """从TypeScript代码提取所有工具（使用经过验证的逻辑）"""
    all_tools = {}

    # 1. 先提取所有 Zod schemas（使用括号深度匹配）
    zod_schemas = {}
    for m in re.finditer(r'const\s+(\w+Schema)\s*=\s*z\.object\s*\(', content):
        sname = m.group(1)
        start = m.end()
        depth, end = 0, start
        for i in range(start, min(start + 10000, len(content))):
            if content[i] == '{': depth += 1
            elif content[i] == '}':
                depth -= 1
                if depth == 0: end = i; break
        if end > start:
            body = content[start:end]
            params = parse_zod_body(body)
            zod_schemas[sname] = params

    if not zod_schemas:
        return all_tools

    # 2. 提取 ToolName enum (或其他工具名枚举)
    tool_enum = {}
    for m in re.finditer(r'(?:enum|const)\s+(?:ToolName|ToolNames|Tools)\s*(?:as const)?\s*\{', content):
        chunk = content[m.start():m.start()+2000]
        for em in re.finditer(r'(\w+)\s*[=:]\s*[\'"](\w[\w-]*)[\'"]', chunk):
            tool_enum[em.group(1)] = em.group(2)
            tool_enum[em.group(2)] = em.group(1)

    # 3. 提取 inputSchema: zodToJsonSchema(SchemaName) 模式 (MCP SDK标准模式)
    # 在每个文件的全部内容中搜索，不要依赖复杂的跨行regex
    # 策略: 找到所有 "name:" 和 "inputSchema: zodToJsonSchema(" 的配对
    tool_blocks = []
    idx = 0
    while idx < len(content):
        # 找 name:
        name_m = re.search(r'name\s*:\s*[\'"]?([\w.]+)[\'"]?', content[idx:])
        if not name_m:
            break
        block_start = idx + name_m.start()

        # 从name位置向后找 description 和 inputSchema (最多800字符内)
        lookahead = content[block_start:block_start+800]

        desc_m = re.search(r'description\s*:\s*[\'"]([^\'"]*)[\'"]', lookahead)
        schema_m = re.search(r'inputSchema\s*:\s*zodToJsonSchema\s*\(\s*(\w+Schema)\s*\)', lookahead)

        if schema_m:
            raw_name = name_m.group(1)
            # 去除 ToolName. 前缀
            enum_key = raw_name.split('.')[-1] if '.' in raw_name else raw_name
            tool_blocks.append({
                'enum_key': enum_key,
                'description': desc_m.group(1) if desc_m else '',
                'schema_name': schema_m.group(1)
            })

        idx = block_start + 1

    for tb in tool_blocks:
        enum_key = tb['enum_key']
        tool_name = tool_enum.get(enum_key, enum_key.lower().replace('_', '-'))
        schema_name = tb['schema_name']
        if schema_name in zod_schemas:
            all_tools[tool_name] = {
                "params": zod_schemas[schema_name],
                "description": tb['description']
            }
        else:
            all_tools[tool_name] = {"params": [], "description": tb['description']}

    # 4. server.tool / mcp.tool("name", ...) 模式
    for m in re.finditer(r'(?:server|mcp)\.tool\s*\(\s*[\'"](\w[\w-]*)[\'"]', content):
        tool_name = m.group(1)
        start = m.end()
        chunk = content[start:start+600]
        sm = re.search(r'(?:inputSchema|parameters)\s*:\s*(\w+Schema)', chunk)
        if sm and sm.group(1) in zod_schemas:
            if tool_name not in all_tools:
                all_tools[tool_name] = {"params": zod_schemas[sm.group(1)], "description": ""}
        else:
            if tool_name not in all_tools:
                all_tools[tool_name] = {"params": [], "description": ""}

    return all_tools

def extract_tools_from_py(content):
    """从Python代码提取工具"""
    tools = {}

    for m in re.finditer(r'@server\.tool\s*\(\s*[\'"](\w[\w-]*)[\'"]\s*\)', content):
        tool_name = m.group(1)
        pos = m.start()
        chunk = content[pos:pos+500]
        fm = re.search(r'(?:async\s+)?def\s+\w+\s*\(([^)]*)\)', chunk)
        if fm:
            params = parse_py_args(fm.group(1))
            dm = re.search(r'["\']description["\']\s*[:=]\s*["\']([^"\']+)["\']', chunk)
            tools[tool_name] = {"params": params, "description": dm.group(1) if dm else ""}

    for m in re.finditer(r'@mcp\.tool\s*\(\s*[\'"](\w[\w-]*)[\'"]\s*\)', content):
        tool_name = m.group(1)
        pos = m.start()
        chunk = content[pos:pos+500]
        fm = re.search(r'(?:async\s+)?def\s+\w+\s*\(([^)]*)\)', chunk)
        if fm:
            tools[tool_name] = {"params": parse_py_args(fm.group(1)), "description": ""}

    for m in re.finditer(r'@tool\s*\(\s*name\s*=\s*["\'](\w[\w-]*)["\']', content):
        tool_name = m.group(1)
        pos = m.start()
        chunk = content[pos:pos+500]
        fm = re.search(r'(?:async\s+)?def\s+\w+\s*\(([^)]*)\)', chunk)
        if fm:
            tools[tool_name] = {"params": parse_py_args(fm.group(1)), "description": ""}

    return tools

def extract_from_content(content, ext):
    if ext in ['ts', 'tsx', 'js', 'jsx', 'mts', 'cts', 'mjs', 'cjs']:
        return extract_tools_from_ts(content)
    elif ext == 'py':
        return extract_tools_from_py(content)
    return {}

def analyze_repo(owner, repo, branches_to_try):
    """分析仓库，尝试多个分支，提取所有工具参数"""
    for branch in branches_to_try:
        tools_found = {}
        source_files = collect_all_source_files(owner, repo, branch, max_files=300)
        print(f"  [DEBUG] Branch={branch}, found {len(source_files)} source files")

        if not source_files:
            continue

        for sf in source_files:
            try:
                content = get_file_content(owner, repo, branch, sf["path"])
                if not content or len(content) < 100:
                    continue
                tools = extract_from_content(content, sf["ext"])
                if tools:
                    print(f"  [DEBUG] File {sf['path']}: {len(tools)} tools extracted")
                    for name, info in tools.items():
                        if name not in tools_found or (not tools_found[name]["params"] and info["params"]):
                            tools_found[name] = info
            except Exception:
                continue

        if tools_found:
            print(f"  [DEBUG] Branch {branch} matched {len(tools_found)} tools")
            return branch, tools_found
        else:
            print(f"  [DEBUG] Branch {branch}: no tools found")

    return None, {}

def normalize(name):
    return re.sub(r'[-_]', '', name.lower())

def report_progress():
    elapsed = time.time() - stats["start_time"]
    rate = stats["processed_repos"] / elapsed if elapsed > 0 else 0
    eta = (stats["total_repos"] - stats["processed_repos"]) / rate if rate > 0 else 0
    success = sum(1 for v in stats.get("repo_results", {}).values() if v.get("count", 0) > 0)

    print("\n" + "="*80)
    print(f"进度汇报 - {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*80)
    print(f"总仓库: {stats['total_repos']} | 总工具: {stats['total_tools']}")
    print(f"已处理: {stats['processed_repos']}/{stats['total_repos']} ({100*stats['processed_repos']/max(1,stats['total_repos']):.1f}%)")
    print(f"有工具的仓库: {success} | 匹配参数的工具: {stats['matched_tools']}")
    print(f"失败: {stats['failed_repos']} | 跳过: {stats['skipped_repos']}")
    if rate > 0:
        print(f"速率: {rate:.2f} repos/s | 预计剩余: {eta/60:.1f} min")
    print("="*80 + "\n")

def main():
    global stats
    print("="*80)
    print("MCP工具参数回源爬取系统 v5")
    print("  - 递归搜索所有代码文件")
    print("  - 多分支尝试")
    print("  - 增量模式（保留已成功提取的参数）")
    print("="*80)

    print("\n[1/4] 加载工具数据...")
    with open(TOOLS_JSON, 'r', encoding='utf-8') as f:
        tools_list = json.load(f)

    repos_tools = defaultdict(list)
    for tool in tools_list:
        src = tool.get("source", "")
        if src:
            repos_tools[src].append(tool)

    stats["total_repos"] = len(repos_tools)
    stats["total_tools"] = len(tools_list)
    print(f"  发现 {stats['total_repos']} 个仓库, {stats['total_tools']} 个工具")

    # 加载进度
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r') as f:
            saved = json.load(f)
            for k, v in saved.items():
                if k in stats and isinstance(stats[k], dict):
                    stats[k].update(v)
                elif k in stats:
                    stats[k] = v
        print(f"  加载进度: {stats['processed_repos']} 已处理")

    print("\n[2/4] 开始爬取仓库...")

    repo_urls = list(repos_tools.keys())
    for i, repo_url in enumerate(repo_urls):
        if (i + 1) % 20 == 0 or i == 0:
            report_progress()

        # 跳过已成功提取到工具的仓库
        if repo_url in stats["repo_results"] and stats["repo_results"][repo_url].get("count", 0) > 0:
            stats["skipped_repos"] += 1
            continue

        # 跳过正在处理的
        if repo_url in stats["repo_results"] and stats["repo_results"][repo_url].get("status") == "processing":
            continue

        print(f"\n[{i+1}/{len(repo_urls)}] {repo_url}")

        m = re.match(r'https?://github\.com/([^/]+)/([^/]+)', repo_url)
        if not m:
            continue

        owner, repo = m.group(1), m.group(2)
        repo = re.sub(r'\.git$', '', repo)

        # 获取默认分支和所有分支
        default_branch = get_default_branch(owner, repo)
        branches = [default_branch]
        if default_branch != "main":
            branches.append("main")
        if default_branch != "master":
            branches.append("master")
        branches = list(dict.fromkeys(branches))  # 去重

        stats["repo_results"][repo_url] = {"status": "processing", "tools": {}, "count": 0}

        branch_used, tools_found = analyze_repo(owner, repo, branches)
        found_count = len(tools_found)

        print(f"  Branches tried: {branches}, Used: {branch_used}, Found: {found_count} tools")

        stats["processed_repos"] += 1
        if found_count > 0:
            stats["repo_results"][repo_url] = {"status": "success", "tools": tools_found, "count": found_count, "branch": branch_used}
        else:
            stats["repo_results"][repo_url] = {"status": "no_tools", "tools": {}, "count": 0, "branch": branch_used}
            stats["failed_repos"] += 1

        if (i + 1) % 10 == 0:
            with open(PROGRESS_FILE, 'w') as f:
                json.dump(stats, f, indent=2)

    # 匹配参数
    print("\n[3/4] 匹配工具参数...")
    updated_tools = []
    matched = 0

    for tool in tools_list:
        src = tool.get("source", "")
        tname = tool.get("name", "")
        norm_t = normalize(tname)
        found_params = []

        if src in stats["repo_results"]:
            repo_data = stats["repo_results"][src]
            if repo_data.get("status") == "success":
                repo_tools = repo_data.get("tools", {})
                for fname, finfo in repo_tools.items():
                    norm_f = normalize(fname)
                    if norm_t == norm_f or norm_t in norm_f or norm_f in norm_t:
                        found_params = finfo.get("params", [])
                        if found_params:
                            matched += 1
                        break

        tool["param"] = found_params
        updated_tools.append(tool)

    stats["matched_tools"] = matched

    print("\n[4/4] 保存结果...")
    print(f"  成功为 {matched} 个工具匹配到参数")

    with open(TOOLS_JSON, 'w', encoding='utf-8') as f:
        json.dump(updated_tools, f, ensure_ascii=False, indent=2)
    with open(PROGRESS_FILE, 'w') as f:
        json.dump(stats, f, indent=2)

    print(f"\n完成! 结果已保存到 {TOOLS_JSON}")
    report_progress()

if __name__ == "__main__":
    main()
