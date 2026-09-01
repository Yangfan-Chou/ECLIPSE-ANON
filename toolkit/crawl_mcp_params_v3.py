#!/usr/bin/env python3
"""
MCP Tool参数回源爬取脚本 v3 (纯GitHub API + 本地解析)
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))


import json
import os
import re
import time
import urllib.request
import urllib.parse
import urllib.error
from collections import defaultdict
from threading import Lock

# 配置
TOOLS_JSON = f"{ECLIPSE_ROOT}/toolkit/tools_extracted.json"
PROGRESS_FILE = f"{ECLIPSE_ROOT}/toolkit/crawl_progress_v3.json"
OUTPUT_JSON = f"{ECLIPSE_ROOT}/toolkit/tools_with_params_v3.json"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "YOUR_GITHUB_TOKEN")

# 全局统计
stats = {
    "total_repos": 0, "total_tools": 0,
    "processed_repos": 0, "matched_tools": 0,
    "failed_repos": 0, "skipped_repos": 0,
    "start_time": time.time(), "last_report_time": time.time(),
    "repo_results": {}
}
stats_lock = Lock()

def check_deepseek_balance():
    try:
        url = "https://api.deepseek.com/v1/user/balance"
        headers = {"Authorization": f"Bearer YOUR_DEEPSEEK_API_KEY", "Content-Type": "application/json"}
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            for b in data.get("balance_infos", []):
                if b.get("currency") == "USD":
                    return f"${b.get('total_balance', 'N/A')} USD"
            return "N/A"
    except:
        return "N/A"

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
                time.sleep(5 * (attempt + 1))
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
            else:
                return None
    return None

def get_repo_default_branch(owner, repo):
    data = github_api(f"https://api.github.com/repos/{owner}/{repo}")
    if data:
        return data.get("default_branch", "main")
    return "main"

def get_file_content(owner, repo, branch, file_path):
    import base64
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{urllib.parse.quote(file_path)}?ref={branch}"
    data = github_api(url)
    if data and "content" in data:
        return base64.b64decode(data["content"]).decode('utf-8', errors='ignore')
    return None

def list_dir(owner, repo, branch, path=""):
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{urllib.parse.quote(path)}?ref={branch}"
    data = github_api(url)
    if data is None:
        return []
    return data if isinstance(data, list) else [data]

def find_source_files(owner, repo, branch):
    """查找所有TS/JS/Python源文件"""
    files = []
    dirs = ["", "src", "mcp", "packages", "src/mcp", "src/server", "server", "lib"]
    seen = set()

    for d in dirs:
        items = list_dir(owner, repo, branch, d)
        for item in items:
            if item.get("type") == "file":
                name = item.get("name", "")
                item_path = item.get("path", d)
                ext = name.split('.')[-1] if '.' in name else ''
                if ext in ['py', 'ts', 'tsx', 'js', 'jsx'] and item_path not in seen:
                    seen.add(item_path)
                    files.append({"path": item_path, "name": name, "ext": ext})
            elif item.get("type") == "dir":
                sub = item.get("path", "")
                if any(k in sub.lower() for k in ['mcp', 'server', 'src']):
                    sub_items = list_dir(owner, repo, branch, sub)
                    for si in sub_items:
                        if si.get("type") == "file":
                            name = si.get("name", "")
                            item_path = si.get("path", sub)
                            ext = name.split('.')[-1] if '.' in name else ''
                            if ext in ['py', 'ts', 'tsx', 'js', 'jsx'] and item_path not in seen:
                                seen.add(item_path)
                                files.append({"path": item_path, "name": name, "ext": ext})
    return files

def parse_zod_schema(body):
    """解析Zod schema体"""
    params = []
    field_pattern = r'(\w+)\s*:\s*z\.(\w+)'
    for m in re.finditer(field_pattern, body):
        pname, ptype = m.group(1), m.group(2)
        rest_start = m.end()
        rest = body[rest_start:rest_start+300]
        param = {"name": pname, "type": map_zod_type(ptype)}
        param["required"] = '.optional()' not in rest[:80] and '.nullish()' not in rest[:80]
        dm = re.search(r'\.describe\s*\(\s*[\'"]([^\'"]+)[\'"]', rest)
        if dm:
            param["description"] = dm.group(1)
        dfm = re.search(r'\.default\s*\(\s*([^)]+)\s*\)', rest)
        if dfm:
            param["default"] = dfm.group(1).strip()
        params.append(param)
    return params

def map_zod_type(zt):
    return {
        'string': 'string', 'number': 'number', 'integer': 'integer',
        'boolean': 'boolean', 'array': 'array', 'object': 'object',
        'date': 'string', 'bigint': 'integer', 'enum': 'string',
        'literal': 'string', 'union': 'any', 'any': 'any',
        'unknown': 'any', 'void': 'null', 'undefined': 'null',
    }.get(zt.lower(), zt)

def parse_json_schema_props(props_block):
    """解析 JSON Schema properties"""
    params = []
    for m in re.finditer(r'(\w+)\s*:\s*\{\s*type\s*:\s*[\'"](\w+)[\'"]', props_block):
        name, typ = m.group(1), m.group(2)
        rest_start = m.end()
        rest = props_block[rest_start:rest_start+300]
        param = {"name": name, "type": typ, "required": True}
        dm = re.search(r'description\s*:\s*[\'"]([^\'"]+)[\'"]', rest)
        if dm:
            param["description"] = dm.group(1)
        dfm = re.search(r'default\s*:\s*([^,}]+)', rest)
        if dfm:
            param["default"] = dfm.group(1).strip()
        params.append(param)
    return params

def parse_py_args(args_str):
    """解析Python函数参数"""
    params = []
    if not args_str.strip() or args_str.strip() in ('self', 'self,'):
        return params
    args_str = re.sub(r'\bself\b,?\s*', '', args_str).strip().rstrip(',')
    if not args_str:
        return params
    args = []
    depth, current = 0, ""
    for c in args_str:
        if c in '([{': depth += 1; current += c
        elif c in ')]}': depth -= 1; current += c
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

def extract_ts_tools(content):
    """从TS/JS提取工具"""
    tools = {}

    # 1. z.object schemas -> server.tool names
    zod_schemas = {}
    for m in re.finditer(r'const\s+(\w+Schema)\s*=\s*z\.object\(\{([^}]+(?:\{[^}]*\}[^}]*)*)\}\)', content, re.DOTALL):
        schema_name, body = m.group(1), m.group(2)
        zod_schemas[schema_name] = parse_zod_schema(body)
        base = schema_name.replace('Schema', '').replace('InputSchema', '').lower()
        tools[base] = {"params": zod_schemas[schema_name], "description": ""}

    # 2. server.tool("name", Schema) calls
    for m in re.finditer(r'(?:server|mcp)\.tool\s*\(\s*[\'"](\w+)[\'"]', content):
        tool_name = m.group(1)
        start = m.end()
        chunk = content[start:start+600]
        sm = re.search(r'(?:inputSchema|parameters)\s*:\s*(\w+Schema)', chunk)
        if sm and sm.group(1) in zod_schemas:
            tools[tool_name] = {"params": zod_schemas[sm.group(1)], "description": ""}
            continue
        im = re.search(r'(?:inputSchema|parameters)\s*:\s*z\.object\s*\(\{([^}]+(?:\{[^}]*\}[^}]*)*)\}\)', chunk, re.DOTALL)
        if im:
            tools[tool_name] = {"params": parse_zod_schema(im.group(1)), "description": ""}

    # 3. inputSchema: { type: "object", properties: {...} }
    for m in re.finditer(r'(?:inputSchema|parameters)\s*:\s*\{\s*type\s*:\s*[\'"]object[\'"][^}]*?properties\s*:\s*\{([^}]+(?:\{[^}]*\}[^}]*)*)\}', content, re.DOTALL):
        props = m.group(1)
        pos = m.start()
        prev = content[max(0, pos-300):pos]
        tm = re.search(r'(?:server|mcp)\.tool\s*\(\s*[\'"](\w+)[\'"]', prev)
        if tm:
            tools[tm.group(1)] = {"params": parse_json_schema_props(props), "description": ""}

    # 4. 查找 describe() 后的工具名关联
    for m in re.finditer(r'\.describe\s*\(\s*[\'"]([^\'"]+)[\'"]\s*\)', content):
        desc = m.group(1)
        pos = m.start()
        prev = content[max(0, pos-200):pos]
        tm = re.search(r'(?:server|mcp)\.tool\s*\(\s*[\'"](\w+)[\'"]', prev)
        if tm and tm.group(1) not in tools:
            tools[tm.group(1)] = {"params": [], "description": desc}

    return tools

def extract_py_tools(content):
    """从Python提取工具"""
    tools = {}

    # @server.tool("name")
    for m in re.finditer(r'@server\.tool\s*\(\s*[\'"](\w+)[\'"]\s*\)', content):
        tool_name = m.group(1)
        pos = m.start()
        chunk = content[pos:pos+500]
        fm = re.search(r'(?:async\s+)?def\s+\w+\s*\(([^)]*)\)', chunk)
        if fm:
            params = parse_py_args(fm.group(1))
            dm = re.search(r'["\']description["\']\s*[:=]\s*["\']([^"\']+)["\']', chunk)
            tools[tool_name] = {"params": params, "description": dm.group(1) if dm else ""}

    # @mcp.tool("name")
    for m in re.finditer(r'@mcp\.tool\s*\(\s*[\'"](\w+)[\'"]\s*\)', content):
        tool_name = m.group(1)
        pos = m.start()
        chunk = content[pos:pos+500]
        fm = re.search(r'(?:async\s+)?def\s+\w+\s*\(([^)]*)\)', chunk)
        if fm:
            tools[tool_name] = {"params": parse_py_args(fm.group(1)), "description": ""}

    # @tool(name="name")
    for m in re.finditer(r'@tool\s*\(\s*name\s*=\s*["\'](\w+)["\']', content):
        tool_name = m.group(1)
        pos = m.start()
        chunk = content[pos:pos+500]
        fm = re.search(r'(?:async\s+)?def\s+\w+\s*\(([^)]*)\)', chunk)
        if fm:
            tools[tool_name] = {"params": parse_py_args(fm.group(1)), "description": ""}

    return tools

def extract_from_content(content, ext):
    if ext in ['ts', 'tsx', 'js', 'jsx']:
        return extract_ts_tools(content)
    elif ext == 'py':
        return extract_py_tools(content)
    return {}

def analyze_repo(owner, repo, branch):
    """分析仓库，提取所有工具参数"""
    tools_found = {}
    source_files = find_source_files(owner, repo, branch)

    for sf in source_files[:20]:
        try:
            content = get_file_content(owner, repo, branch, sf["path"])
            if not content or len(content) < 100:
                continue
            tools = extract_from_content(content, sf["ext"])
            for name, info in tools.items():
                if name not in tools_found or not tools_found[name]["params"]:
                    tools_found[name] = info
        except:
            continue

    return tools_found

def normalize(name):
    return re.sub(r'[-_]', '', name.lower())

def report_progress():
    elapsed = time.time() - stats["start_time"]
    rate = stats["processed_repos"] / elapsed if elapsed > 0 else 0
    eta = (stats["total_repos"] - stats["processed_repos"]) / rate if rate > 0 else 0
    balance = check_deepseek_balance()

    print("\n" + "="*80)
    print(f"进度汇报 - {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*80)
    print(f"总仓库数: {stats['total_repos']}")
    print(f"总工具数: {stats['total_tools']}")
    print(f"已处理仓库: {stats['processed_repos']}/{stats['total_repos']} ({100*stats['processed_repos']/max(1,stats['total_repos']):.1f}%)")
    print(f"成功匹配参数的工具: {stats['matched_tools']}")
    print(f"失败仓库: {stats['failed_repos']}")
    print(f"跳过(已存在)的仓库: {stats['skipped_repos']}")
    if rate > 0:
        print(f"处理速率: {rate:.3f} repos/sec, 预计剩余: {eta/60:.1f} 分钟")
    print(f"DeepSeek API余额: {balance}")
    print("="*80 + "\n")

    stats["last_report_time"] = time.time()

def main():
    global stats
    print("="*80)
    print("MCP工具参数回源爬取系统 v3 (纯GitHub API)")
    print("="*80)

    # 加载工具数据
    print("\n[1/4] 加载工具数据...")
    with open(TOOLS_JSON, 'r', encoding='utf-8') as f:
        tools_list = json.load(f)

    # 按仓库分组
    repos_tools = defaultdict(list)
    for tool in tools_list:
        src = tool.get("source", "")
        if src:
            repos_tools[src].append(tool)

    stats["total_repos"] = len(repos_tools)
    stats["total_tools"] = len(tools_list)
    print(f"  发现 {stats['total_repos']} 个仓库, {stats['total_tools']} 个工具")

    # 加载已有进度
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r') as f:
            saved = json.load(f)
            for k, v in saved.items():
                if k in stats and isinstance(stats[k], dict):
                    stats[k].update(v)
                elif k in stats:
                    stats[k] = v
        print(f"  加载进度: {stats['processed_repos']}/{stats['total_repos']} 已处理")

    # 处理仓库
    print("\n[2/4] 开始爬取仓库...")
    repo_urls = list(repos_tools.keys())

    for i, repo_url in enumerate(repo_urls):
        # 每30个仓库汇报一次
        if (i + 1) % 30 == 0 or i == 0:
            report_progress()

        # 跳过已处理的
        if repo_url in stats.get("repo_results", {}) and stats["repo_results"][repo_url].get("status") == "success":
            stats["skipped_repos"] += 1
            continue

        print(f"\n[{i+1}/{len(repo_urls)}] {repo_url[:70]}")

        # 解析URL
        m = re.match(r'https?://github\.com/([^/]+)/([^/]+?)(?:\.git)?(?:/tree/[^/]+)?(?:/.*)?', repo_url)
        if not m:
            print(f"  [SKIP] Invalid URL")
            continue

        owner, repo = m.group(1), m.group(2).split('/')[0]
        repo = re.sub(r'\.git$', '', repo)

        # 获取分支
        branch = get_repo_default_branch(owner, repo)
        if not branch:
            stats["failed_repos"] += 1
            continue

        # 分析
        tools_found = analyze_repo(owner, repo, branch)
        found_count = len(tools_found)
        print(f"  Branch: {branch}, Found: {found_count} tools")

        stats["processed_repos"] += 1
        if found_count > 0:
            stats["repo_results"][repo_url] = {"status": "success", "tools": tools_found, "count": found_count}
        else:
            stats["repo_results"][repo_url] = {"status": "no_tools", "tools": {}, "count": 0}

        # 每20个保存一次
        if (i + 1) % 20 == 0:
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

    # 保存
    print("\n[4/4] 保存结果...")
    print(f"  成功为 {matched} 个工具匹配到参数")

    with open(TOOLS_JSON, 'w', encoding='utf-8') as f:
        json.dump(updated_tools, f, ensure_ascii=False, indent=2)
    with open(OUTPUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(updated_tools, f, ensure_ascii=False, indent=2)
    with open(PROGRESS_FILE, 'w') as f:
        json.dump(stats, f, indent=2)

    print(f"\n完成! 结果已保存到 {TOOLS_JSON}")
    report_progress()

if __name__ == "__main__":
    main()
