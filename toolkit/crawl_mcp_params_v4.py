#!/usr/bin/env python3
"""
MCP Tool参数回源爬取脚本 v4
支持多种MCP工具定义模式:
1. server.tool("name", ...)
2. z.object schemas + ToolName enum (MCP SDK模式)
3. @server.tool / @mcp.tool 装饰器
4. inputSchema: { type: "object", properties: {...} }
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
PROGRESS_FILE = f"{ECLIPSE_ROOT}/toolkit/crawl_progress_v4.json"
OUTPUT_JSON = f"{ECLIPSE_ROOT}/toolkit/tools_with_params_v4.json"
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
    dirs = ["", "src", "mcp", "packages", "src/mcp", "src/server", "server", "lib", "src/tools"]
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
                if any(k in sub.lower() for k in ['mcp', 'server', 'src', 'tools']):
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

def parse_zod_schema_body(body):
    """解析Zod schema体中的字段"""
    params = []
    # 匹配 field: z.type()... 模式
    field_pattern = r'(\w+)\s*:\s*z\.(\w+)'
    for m in re.finditer(field_pattern, body):
        pname, ptype = m.group(1), m.group(2)
        rest_start = m.end()
        rest = body[rest_start:rest_start+400]
        param = {"name": pname, "type": map_zod_type(ptype)}
        param["required"] = '.optional()' not in rest[:100] and '.nullish()' not in rest[:100] and '.default(' not in rest[:100]
        dm = re.search(r'\.describe\s*\(\s*[\'"]([^\'"]*)[\'"]', rest)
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
        'nan': 'number', 'symbol': 'string', 'buffer': 'string',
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
    if not args_str.strip() or re.sub(r'\s', '', args_str.strip()) in ('self', 'self,'):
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

def extract_enum_values(content, enum_name):
    """从enum中提取值"""
    # enum ToolName { GET_CONTROLLER_STATUS = 'get_controller_status', ... }
    enum_pattern = rf'(?:enum|const)\s+{re.escape(enum_name)}\s*(?:as const)?\s*\{{([^}}]+)\}}'
    m = re.search(enum_pattern, content, re.DOTALL)
    if not m:
        return {}

    enum_body = m.group(1)
    values = {}

    # 匹配 KEY = 'value' 或 KEY: 'value' 模式
    for m2 in re.finditer(r'(\w+)\s*[=:]\s*[\'"](\w[\w-]*)[\'"]', enum_body):
        key, value = m2.group(1), m2.group(2)
        values[key] = value
        values[value] = key  # 反向映射

    return values

def extract_zod_schemas(content):
    """从Zod schemas提取参数"""
    schema_params = {}

    # 匹配 const SchemaNameSchema = z.object({ ... })
    # 使用括号深度匹配来处理嵌套
    for m in re.finditer(r'const\s+(\w+Schema)\s*=\s*z\.object\s*\(', content):
        schema_name = m.group(1)
        start = m.end()
        depth = 0
        end = start
        for i in range(start, min(start + 10000, len(content))):
            if content[i] == '{':
                depth += 1
            elif content[i] == '}':
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end > start:
            body = content[start:end]
            params = parse_zod_schema_body(body)
            # Always record the schema, even if params list is empty (some tools take no params)
            schema_params[schema_name] = params

    return schema_params

def extract_tools_from_ts(content):
    """从TypeScript代码提取所有工具"""
    all_tools = {}

    # 1. 先提取所有 Zod schemas
    zod_schemas = extract_zod_schemas(content)

    # 2. 提取 ToolName enum (或其他工具名枚举)
    tool_name_enum_values = {}
    for m in re.finditer(r'(?:enum|const)\s+(?:ToolName|ToolNames|Tools)\s*(?:as const)?\s*\{', content):
        enum_start = m.start()
        enum_chunk = content[enum_start:enum_start+2000]
        for em in re.finditer(r'(\w+)\s*[=:]\s*[\'"](\w[\w-]*)[\'"]', enum_chunk):
            key, val = em.group(1), em.group(2)
            tool_name_enum_values[key] = val
            tool_name_enum_values[val] = key

    # 3. 提取 inputSchema: zodToJsonSchema(SchemaName) 模式 (MCP SDK)
    # 这种模式: name: ToolName.GET_CONTROLLER_STATUS, inputSchema: zodToJsonSchema(GetControllerStatusSchema)
    tool_schema_pattern = r'name\s*:\s*(?:ToolName\.)?(\w+)[,\s]*description\s*:\s*[\'"]([^\'"]*)[\'"][^}]*?inputSchema\s*:\s*zodToJsonSchema\s*\(\s*(\w+Schema)\s*\)'
    for m in re.finditer(tool_schema_pattern, content, re.DOTALL):
        enum_key = m.group(1)
        description = m.group(2)
        schema_name = m.group(3)

        # 从enum获取工具名
        tool_name = tool_name_enum_values.get(enum_key, enum_key.lower().replace('_', '-'))
        if schema_name in zod_schemas:
            all_tools[tool_name] = {
                "params": zod_schemas[schema_name],
                "description": description
            }
        else:
            all_tools[tool_name] = {"params": [], "description": description}

    # 4. 提取 inputSchema: { type: "object", properties: {...} } 模式
    for m in re.finditer(r'inputSchema\s*:\s*\{\s*type\s*:\s*[\'"]object[\'"][^}]*?properties\s*:\s*\{([^}]+(?:\{[^}]*\}[^}]*)*)\}', content, re.DOTALL):
        props = m.group(1)
        params = parse_json_schema_props(props)
        # 找前面的name
        pos = m.start()
        prev = content[max(0, pos-300):pos]
        nm = re.search(r'name\s*:\s*(?:ToolName\.)?(\w+)', prev)
        if nm:
            enum_key = nm.group(1)
            tool_name = tool_name_enum_values.get(enum_key, enum_key.lower().replace('_', '-'))
            if tool_name not in all_tools:
                all_tools[tool_name] = {"params": params, "description": ""}

    # 5. 提取 server.tool("name", ...) 模式
    for m in re.finditer(r'(?:server|mcp)\.tool\s*\(\s*[\'"](\w[\w-]*)[\'"]', content):
        tool_name = m.group(1)
        start = m.end()
        chunk = content[start:start+600]

        # 找 inputSchema: 或 parameters:
        sm = re.search(r'(?:inputSchema|parameters)\s*:\s*(\w+Schema)', chunk)
        if sm and sm.group(1) in zod_schemas:
            all_tools[tool_name] = {"params": zod_schemas[sm.group(1)], "description": ""}
            continue

        # inline z.object
        im = re.search(r'(?:inputSchema|parameters)\s*:\s*z\.object\s*\(\{([^}]+(?:\{[^}]*\}[^}]*)*)\}\)', chunk, re.DOTALL)
        if im:
            params = parse_zod_schema_body(im.group(1))
            all_tools[tool_name] = {"params": params, "description": ""}

    # 6. 从 switch(name) case ToolName.XXX: 提取工具名
    for m in re.finditer(r'case\s+(?:ToolName\.)?(\w+)\s*:', content):
        enum_key = m.group(1)
        tool_name = tool_name_enum_values.get(enum_key, enum_key.lower().replace('_', '-'))
        if tool_name not in all_tools:
            all_tools[tool_name] = {"params": [], "description": ""}

    # 7. 从 describe() 关联
    for m in re.finditer(r'\.describe\s*\(\s*[\'"]([^\'"]+)[\'"]\s*\)', content):
        desc = m.group(1)
        pos = m.start()
        prev = content[max(0, pos-300):pos]
        nm = re.search(r'(?:server|mcp)\.tool\s*\(\s*[\'"](\w[\w-]*)[\'"]', prev)
        if nm:
            tool_name = nm.group(1)
            if tool_name not in all_tools:
                all_tools[tool_name] = {"params": [], "description": desc}

    return all_tools

def extract_tools_from_py(content):
    """从Python代码提取工具"""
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

    # ToolName = Enum 模式
    tool_enum = {}
    for m in re.finditer(r'class\s+(\w*(?:Tool|Command|Action)\w*)\s*\(.*?(?:Enum|str)\)', content, re.DOTALL):
        enum_name = m.group(1)
        pos = m.start()
        chunk = content[pos:pos+1000]
        for em in re.finditer(r'(\w+)\s*[=:]\s*["\'](\w[\w-]*)["\']', chunk):
            k, v = em.group(1), em.group(2)
            tool_enum[k] = v

    return tools

def extract_from_content(content, ext):
    if ext in ['ts', 'tsx', 'js', 'jsx']:
        return extract_tools_from_ts(content)
    elif ext == 'py':
        return extract_tools_from_py(content)
    return {}

def analyze_repo(owner, repo, branch):
    """分析仓库，提取所有工具参数"""
    tools_found = {}
    source_files = find_source_files(owner, repo, branch)

    for sf in source_files[:25]:
        try:
            content = get_file_content(owner, repo, branch, sf["path"])
            if not content or len(content) < 100:
                continue
            tools = extract_from_content(content, sf["ext"])
            for name, info in tools.items():
                if name not in tools_found or (not tools_found[name]["params"] and info["params"]):
                    tools_found[name] = info
        except Exception as e:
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
    print(f"已处理: {stats['processed_repos']}/{stats['total_repos']} ({100*stats['processed_repos']/max(1,stats['total_repos']):.1f}%)")
    print(f"成功匹配参数: {stats['matched_tools']} 个工具")
    print(f"失败仓库: {stats['failed_repos']}")
    if rate > 0:
        print(f"速率: {rate:.3f} repos/sec, 预计剩余: {eta/60:.1f} 分钟")
    print(f"DeepSeek余额: {balance}")
    print("="*80 + "\n")
    stats["last_report_time"] = time.time()

def main():
    global stats
    print("="*80)
    print("MCP工具参数回源爬取系统 v4")
    print("="*80)

    # 加载工具数据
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
        print(f"  加载进度: {stats['processed_repos']}/{stats['total_repos']} 已处理")

    print("\n[2/4] 开始爬取仓库...")

    repo_urls = list(repos_tools.keys())
    for i, repo_url in enumerate(repo_urls):
        if (i + 1) % 20 == 0 or i == 0:
            report_progress()

        if repo_url in stats.get("repo_results", {}) and stats["repo_results"][repo_url].get("status") == "success":
            stats["skipped_repos"] += 1
            continue

        print(f"\n[{i+1}/{len(repo_urls)}] {repo_url[:70]}")

        m = re.match(r'https?://github\.com/([^/]+)/([^/]+?)(?:\.git)?(?:/tree/[^/]+)?(?:/.*)?', repo_url)
        if not m:
            continue

        owner, repo = m.group(1), m.group(2).split('/')[0]
        repo = re.sub(r'\.git$', '', repo)

        branch = get_repo_default_branch(owner, repo)
        if not branch:
            stats["failed_repos"] += 1
            continue

        tools_found = analyze_repo(owner, repo, branch)
        found_count = len(tools_found)
        print(f"  Branch: {branch}, Found: {found_count} tools")

        stats["processed_repos"] += 1
        if found_count > 0:
            stats["repo_results"][repo_url] = {"status": "success", "tools": tools_found, "count": found_count}
        else:
            stats["repo_results"][repo_url] = {"status": "no_tools", "tools": {}, "count": 0}

        if (i + 1) % 10 == 0:
            with open(PROGRESS_FILE, 'w') as f:
                json.dump(stats, f, indent=2)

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
                    # 精确匹配或包含关系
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
    with open(OUTPUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(updated_tools, f, ensure_ascii=False, indent=2)
    with open(PROGRESS_FILE, 'w') as f:
        json.dump(stats, f, indent=2)

    print(f"\n完成! 结果已保存到 {TOOLS_JSON}")
    report_progress()

if __name__ == "__main__":
    main()
