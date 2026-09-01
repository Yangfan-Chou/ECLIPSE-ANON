#!/usr/bin/env python3
"""
MCP Tool参数回源爬取脚本 v2
策略: GitHub API爬取 + 本地代码解析 + DeepSeek API兜底
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))


import json
import os
import re
import time
import hashlib
from pathlib import Path
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
import urllib.request
import urllib.parse
import urllib.error

# 配置
TOOLS_JSON = f"{ECLIPSE_ROOT}/toolkit/tools_extracted.json"
PROGRESS_FILE = f"{ECLIPSE_ROOT}/toolkit/crawl_progress_v2.json"
OUTPUT_JSON = f"{ECLIPSE_ROOT}/toolkit/tools_with_params_v2.json"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "YOUR_GITHUB_TOKEN")
DEEPSEEK_API_KEY = "YOUR_DEEPSEEK_API_KEY"
DEEPSEEK_BASE_URL = "https://api.deepseek.com"

# 进度
stats = {
    "total_repos": 0,
    "total_tools": 0,
    "processed_repos": 0,
    "processed_tools": 0,
    "matched_tools": 0,
    "failed_repos": 0,
    "local_matched": 0,
    "ds_matched": 0,
    "start_time": time.time(),
    "last_report_time": time.time(),
    "repo_results": {}
}

stats_lock = Lock()

def check_deepseek_balance():
    """检查DeepSeek API余额"""
    try:
        url = f"{DEEPSEEK_BASE_URL}/v1/user/balance"
        headers = {
            "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
            "Content-Type": "application/json"
        }
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            if "balance_infos" in data:
                for b in data["balance_infos"]:
                    if b.get("currency") == "USD":
                        return f"${b.get('total_balance', 'N/A')} USD"
            return "N/A"
    except:
        return "N/A"

def github_api(url, retries=3):
    """GitHub API请求，带重试"""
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
                # Rate limit
                reset = e.headers.get('X-RateLimit-Reset')
                if reset:
                    wait_time = int(reset) - int(time.time()) + 5
                    print(f"[WARN] Rate limited. Waiting {wait_time}s...")
                    time.sleep(min(wait_time, 60))
                else:
                    time.sleep(60)
            elif e.code == 404:
                return None
            else:
                time.sleep(5)
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(2 ** attempt)
            else:
                print(f"[ERROR] GitHub API failed after {retries} attempts: {e}")
                return None
    return None

def get_repo_info(owner, repo):
    """获取仓库信息"""
    data = github_api(f"https://api.github.com/repos/{owner}/{repo}")
    if data:
        return {
            "default_branch": data.get("default_branch", "main"),
            "description": data.get("description", ""),
            "language": data.get("language", "")
        }
    return None

def get_file_content(owner, repo, branch, file_path):
    """获取文件内容"""
    import base64
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{urllib.parse.quote(file_path)}?ref={branch}"
    data = github_api(url)
    if data and "content" in data:
        return base64.b64decode(data["content"]).decode('utf-8', errors='ignore')
    return None

def list_directory(owner, repo, branch, path=""):
    """列出目录内容"""
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{urllib.parse.quote(path)}?ref={branch}"
    data = github_api(url)
    if data is None:
        return []
    if isinstance(data, list):
        return data
    return [data] if isinstance(data, dict) else []

def find_source_files(owner, repo, branch, depth=0):
    """递归查找MCP相关源文件"""
    if depth > 3:
        return []

    files = []
    dirs_to_check = ["", "src", "src/mcp", "packages", "mcp", "server", "lib", "src/server"]

    for d in dirs_to_check:
        try:
            items = list_directory(owner, repo, branch, d)
            for item in items:
                if item.get("type") == "file":
                    name = item.get("name", "")
                    path = item.get("path", d)
                    ext = name.split('.')[-1] if '.' in name else ''
                    if ext in ['py', 'ts', 'tsx', 'js', 'jsx']:
                        files.append({"path": path, "name": name, "ext": ext})
                elif item.get("type") == "dir":
                    subdir = item.get("path", "")
                    if any(k in subdir.lower() for k in ['mcp', 'server', 'src']):
                        sub_files = find_source_files(owner, repo, branch, depth+1)
                        files.extend(sub_files)
        except:
            continue

    # 去重
    seen = set()
    unique = []
    for f in files:
        if f["path"] not in seen:
            seen.add(f["path"])
            unique.append(f)
    return unique

def extract_params_from_content(content, ext):
    """从文件内容中提取工具参数"""
    tools = {}

    if ext in ['ts', 'tsx', 'js', 'jsx']:
        tools = extract_ts_tools(content)
    elif ext == 'py':
        tools = extract_py_tools(content)

    return tools

def extract_ts_tools(content):
    """从TypeScript/JavaScript提取工具定义"""
    tools = {}

    # 模式1: Zod schema定义 -> tool名称
    # const SchemaNameSchema = z.object({ ... })
    # server.tool("name", ...) 或 mcp.tool(...)

    # 匹配 z.object({ ... }) 定义
    zod_schemas = {}

    # 找出所有 zod schema 定义
    schema_pattern = r'const\s+(\w+Schema)\s*=\s*z\.object\(\{([^}]+(?:\{[^}]*\}[^}]*)*)\}\)'
    for m in re.finditer(schema_pattern, content, re.DOTALL):
        schema_name = m.group(1)
        schema_body = m.group(2)
        zod_schemas[schema_name] = parse_zod_schema(schema_body)
        tools[schema_name.replace('Schema', '').lower()] = {
            "params": zod_schemas[schema_name],
            "description": ""
        }

    # 模式2: 直接在z.object内定义的schema
    direct_schema = r'z\.object\(\{([^}]+(?:\{[^}]*\}[^}]*)*)\}\)\.describe\([\'"]([^\'"]+)[\'"]\)'
    for m in re.finditer(direct_schema, content, re.DOTALL):
        schema_body = m.group(1)
        desc = m.group(2)
        params = parse_zod_schema(schema_body)
        # 尝试找工具名
        # 查找接下来的 server.tool 或 mcp.tool

    # 模式3: server.tool("tool_name", Schema) 或 server.tool("tool_name", ..., Schema)
    tool_pattern = r'(?:server|mcp)\.tool\s*\(\s*[\'"](\w+)[\'"]\s*,\s*(?:async\s+)?(?:function\s+)?\([^)]*\)\s*(?:=>)?\s*\{[^}]*?(?:inputSchema|parameters)\s*:\s*([^,)]+)'
    for m in re.finditer(tool_pattern, content, re.DOTALL):
        tool_name = m.group(1)
        schema_ref = m.group(2).strip()

    # 模式4: 查找 server.tool 调用，从上下文推断schema
    tool_calls = re.finditer(r'(?:server|mcp)\.tool\s*\(\s*[\'"](\w+)[\'"]', content)
    for m in tool_calls:
        tool_name = m.group(1)
        start = m.end()
        # 往后找500字符
        chunk = content[start:start+500]
        # 找对应的schema
        schema_match = re.search(r'(?:inputSchema|parameters)\s*:\s*(\w+Schema)', chunk)
        if schema_match:
            schema_name = schema_match.group(1)
            if schema_name in zod_schemas:
                tools[tool_name] = {
                    "params": zod_schemas[schema_name],
                    "description": ""
                }
                continue

        # 尝试解析inline z.object
        inline_match = re.search(r'(?:inputSchema|parameters)\s*:\s*z\.object\s*\(\{([^}]+(?:\{[^}]*\}[^}]*)*)\}\)', chunk)
        if inline_match:
            schema_body = inline_match.group(1)
            tools[tool_name] = {
                "params": parse_zod_schema(schema_body),
                "description": ""
            }

    # 模式5: 查找 inputSchema: { properties: { ... } }
    inputschema_pattern = r'(?:inputSchema|parameters)\s*:\s*\{\s*type\s*:\s*[\'"]object[\'"]\s*,\s*(?:description\s*:\s*[\'"]([^\'"]*)[\'"]\s*,)?\s*properties\s*:\s*\{([^}]+(?:\{[^}]*\}[^}]*)*)\}'
    for m in re.finditer(inputschema_pattern, content, re.DOTALL):
        desc = m.group(1) or ""
        props = m.group(2)
        # 尝试找到对应的工具名 - 查找前面最近的 tool(...)
        pos = m.start()
        search_start = max(0, pos - 200)
        prev_chunk = content[search_start:pos]
        tool_match = re.search(r'(?:server|mcp)\.tool\s*\(\s*[\'"](\w+)[\'"]', prev_chunk)
        if tool_match:
            tool_name = tool_match.group(1)
            tools[tool_name] = {
                "params": parse_json_schema_props(props),
                "description": desc
            }

    # 模式6: 从 toolHandlers 或 tools 数组中提取
    tool_handler_pattern = r'(?:toolHandlers|tools)\s*\[\s*[\'"](\w+)[\'"]\s*\]\s*=\s*\{[^}]*(?:inputSchema|parameters)\s*:\s*([^,}]+)'
    for m in re.finditer(tool_handler_pattern, content, re.DOTALL):
        tool_name = m.group(1)
        schema_ref = m.group(2).strip()
        if schema_ref in zod_schemas:
            tools[tool_name] = {"params": zod_schemas[schema_ref], "description": ""}

    # 模式7: forEach tool definitions
    foreach_pattern = r'forEach\s*\(\s*(?:tool|item)\s*=>\s*\{[^}]*(?:name|toolName)\s*:\s*[\'"](\w+)[\'"][^}]*(?:inputSchema|parameters)\s*:\s*([^,}]+)'
    for m in re.finditer(foreach_pattern, content, re.DOTALL):
        tool_name = m.group(1)
        schema_ref = m.group(2).strip()
        if schema_ref in zod_schemas:
            tools[tool_name] = {"params": zod_schemas[schema_ref], "description": ""}

    return tools

def parse_zod_schema(schema_body):
    """解析Zod schema体"""
    params = []

    # 匹配字段: fieldName: z.type().describe("desc").optional()
    field_pattern = r'(\w+)\s*:\s*z\.(\w+)'
    for m in re.finditer(field_pattern, schema_body):
        field_name = m.group(1)
        field_type = m.group(2)
        param = {"name": field_name, "type": map_zod_type(field_type)}

        # 查找默认值
        start = m.end()
        rest = schema_body[start:start+200]
        default_match = re.search(r'\.default\s*\(\s*([^)]+)\s*\)', rest)
        if default_match:
            param["default"] = default_match.group(1).strip()

        # 查找optional
        if '.optional()' in rest[:100] or '.nullish()' in rest[:100]:
            param["required"] = False
        else:
            param["required"] = True

        # 查找describe
        desc_match = re.search(r'\.describe\s*\(\s*[\'"]([^\'"]+)[\'"]', rest)
        if desc_match:
            param["description"] = desc_match.group(1)

        params.append(param)

    return params

def parse_json_schema_props(props_block):
    """解析JSON Schema properties块"""
    params = []

    # 匹配 $name: { type: "string", description: "...", default: ... }
    prop_pattern = r'(\w+)\s*:\s*\{\s*type\s*:\s*[\'"](\w+)[\'"]'
    for m in re.finditer(prop_pattern, props_block):
        name = m.group(1)
        type_str = m.group(2)
        param = {"name": name, "type": type_str, "required": True}

        # 查找后续的description
        start = m.end()
        rest = props_block[start:start+300]
        desc_match = re.search(r'description\s*:\s*[\'"]([^\'"]+)[\'"]', rest)
        if desc_match:
            param["description"] = desc_match.group(1)

        default_match = re.search(r'default\s*:\s*([^,}]+)', rest)
        if default_match:
            param["default"] = default_match.group(1).strip()

        params.append(param)

    return params

def map_zod_type(zod_type):
    """映射Zod类型到JSON类型"""
    mapping = {
        'string': 'string', 'number': 'number', 'integer': 'integer',
        'boolean': 'boolean', 'array': 'array', 'object': 'object',
        'date': 'string', 'bigint': 'integer', 'symbol': 'string',
        'undefined': 'null', 'void': 'null', 'any': 'any',
        'enum': 'string', 'nativeEnum': 'string',
        'record': 'object', 'map': 'object', 'set': 'array',
        'literal': 'string', 'union': 'any', 'discriminatedUnion': 'any',
        'intersect': 'object', 'pick': 'object', 'omit': 'object',
        'partial': 'object', 'required': 'object', 'deepPartial': 'object',
        'tuple': 'array', 'never': 'null', 'unknown': 'any',
    }
    return mapping.get(zod_type.lower(), zod_type)

def extract_py_tools(content):
    """从Python代码提取工具定义"""
    tools = {}

    # 模式1: @server.tool("name") 装饰器
    tool_decorator = r'@server\.tool\s*\(\s*[\'"](\w+)[\'"]\s*\)'
    for m in re.finditer(tool_decorator, content):
        tool_name = m.group(1)
        pos = m.start()
        # 往后找函数定义
        chunk = content[pos:pos+500]
        func_match = re.search(r'def\s+(\w+)\s*\(([^)]*)\)', chunk)
        if func_match:
            func_name = func_match.group(1)
            args = func_match.group(2)
            params = parse_py_args(args)
            tools[tool_name] = {"params": params, "description": ""}
            # 查找description
            desc_match = re.search(r'["\']description["\']\s*[:=]\s*["\']([^"\']+)["\']', chunk)
            if desc_match:
                tools[tool_name]["description"] = desc_match.group(1)

    # 模式2: @mcp.tool() 装饰器
    tool_decorator2 = r'@mcp\.tool\s*\(\s*[\'"](\w+)[\'"]\s*\)'
    for m in re.finditer(tool_decorator2, content):
        tool_name = m.group(1)
        pos = m.start()
        chunk = content[pos:pos+500]
        func_match = re.search(r'async\s+def\s+(\w+)\s*\(([^)]*)\)', chunk)
        if func_match:
            func_name = func_match.group(1)
            args = func_match.group(2)
            params = parse_py_args(args)
            tools[tool_name] = {"params": params, "description": ""}

    # 模式3: @tool() 装饰器
    tool_decorator3 = r'@tool\s*\(\s*name\s*=\s*["\'](\w+)["\']'
    for m in re.finditer(tool_decorator3, content):
        tool_name = m.group(1)
        pos = m.start()
        chunk = content[pos:pos+500]
        func_match = re.search(r'async\s+def\s+(\w+)\s*\(([^)]*)\)', chunk)
        if func_match:
            args = func_match.group(2)
            params = parse_py_args(args)
            tools[tool_name] = {"params": params, "description": ""}

    # 模式4: InputModel 或 Pydantic 模型定义
    pydantic_model = r'class\s+(\w+(?:Input|Tool|Params|Schema)[^:]*)\s*\(.*?(?:BaseModel|InputModel)'
    for m in re.finditer(pydantic_model, content, re.DOTALL):
        model_name = m.group(1)
        # 找字段定义
        pos = m.end()
        chunk = content[pos:pos+500]
        fields = re.findall(r'(\w+)\s*:\s*(\w+)', chunk)
        if fields:
            params = [{"name": f[0], "type": f[1]} for f in fields]
            # 关联到工具
            base_name = model_name.replace('Input', '').replace('Tool', '').replace('Params', '').replace('Schema', '').lower()
            tools[base_name] = {"params": params, "description": ""}

    return tools

def parse_py_args(args_str):
    """解析Python函数参数"""
    params = []
    if not args_str.strip() or args_str.strip() == 'self':
        return params

    # 分割参数
    args_str = args_str.strip()
    # 移除 self 和 cls
    args_str = re.sub(r'\bself\b,?\s*', '', args_str)
    args_str = re.sub(r'\bcls\b,?\s*', '', args_str)
    args_str = args_str.strip().rstrip(',')

    if not args_str:
        return params

    # 简单解析: name: type = default
    # 处理嵌套括号
    args = []
    depth = 0
    current = ""
    for c in args_str:
        if c in '([{':
            depth += 1
            current += c
        elif c in ')]}':
            depth -= 1
            current += c
        elif c == ',' and depth == 0:
            args.append(current.strip())
            current = ""
        else:
            current += c
    if current.strip():
        args.append(current.strip())

    for arg in args:
        arg = arg.strip()
        if not arg:
            continue
        # 解析 name: type = default 或 name = default
        match = re.match(r'(\w+)\s*:\s*(\w+)\s*(?:=\s*(.+))?$', arg)
        if match:
            name, ptype, default = match.groups()
            param = {"name": name, "type": ptype, "required": default is None}
            if default:
                param["default"] = default.strip()
        else:
            match = re.match(r'(\w+)\s*=\s*(.+)', arg)
            if match:
                name, default = match.groups()
                param = {"name": name, "type": "any", "required": False, "default": default.strip()}
            else:
                match = re.match(r'(\w+)', arg)
                if match:
                    param = {"name": match.group(1), "type": "any", "required": True}
                else:
                    continue

        params.append(param)

    return params

def normalize_name(name):
    """规范化工具名以便匹配"""
    return re.sub(r'[-_]', '', name.lower())

def analyze_repo(owner, repo, branch):
    """分析单个仓库"""
    print(f"  Analyzing {owner}/{repo} (branch: {branch})...")

    all_tools = {}

    # 找源文件
    source_files = find_source_files(owner, repo, branch)
    print(f"    Found {len(source_files)} source files")

    for sf in source_files[:15]:  # 限制每个仓库分析的文件数
        try:
            content = get_file_content(owner, repo, branch, sf["path"])
            if not content:
                continue

            tools = extract_params_from_content(content, sf["ext"])
            if tools:
                print(f"    {sf['path']}: {len(tools)} tools")
                for name, info in tools.items():
                    if name not in all_tools or not all_tools[name]["params"]:
                        all_tools[name] = info
        except Exception as e:
            continue

    return all_tools

def use_deepseek_for_missing(tools_list, source, repo_url):
    """使用DeepSeek API分析缺失的工具（兜底方案）"""
    # 获取工具名列表
    tool_names = [t.get("name", "") for t in tools_list if t.get("source") == source]

    prompt = f"""你是一个MCP (Model Context Protocol) 工具分析专家。请分析以下GitHub仓库中的MCP server代码，找出工具的真实参数定义。

仓库: {repo_url}
工具名列表: {', '.join(tool_names)}

请返回JSON格式的工具参数信息，格式如下:
{{
  "tool_name": {{
    "params": [
      {{"name": "param1", "type": "string", "description": "参数描述", "required": true}},
      {{"name": "param2", "type": "integer", "description": "参数描述", "required": false, "default": 10}}
    ],
    "description": "工具描述"
  }}
}}

请尽可能多地从代码中提取准确的参数信息。如果无法确定参数，返回空数组。
只返回JSON，不要有其他文字。"""

    try:
        import urllib.request

        url = f"{DEEPSEEK_BASE_URL}/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": "deepseek-chat",
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 4000,
            "temperature": 0.1
        }

        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(url, data=data, headers=headers, method='POST')

        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode('utf-8'))
            content = result.get("choices", [{}])[0].get("message", {}).get("content", "")
            # 提取JSON
            json_match = re.search(r'\{[\s\S]*\}', content)
            if json_match:
                return json.loads(json_match.group())
    except Exception as e:
        print(f"    [WARN] DeepSeek API failed: {e}")

    return {}

def report_progress():
    """汇报进度"""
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
    print(f"本地匹配工具: {stats['local_matched']}")
    print(f"DeepSeek匹配工具: {stats['ds_matched']}")
    print(f"失败仓库: {stats['failed_repos']}")
    if rate > 0:
        print(f"处理速率: {rate:.3f} repos/sec, 预计剩余: {eta/60:.1f} 分钟")
    print(f"DeepSeek API余额: {balance}")
    print("="*80 + "\n")

    stats["last_report_time"] = time.time()

def main():
    global stats

    print("="*80)
    print("MCP工具参数回源爬取系统 v2")
    print("策略: GitHub API + 本地解析 + DeepSeek兜底")
    print("="*80)

    # 加载工具数据
    print("\n[1/5] 加载工具数据...")
    with open(TOOLS_JSON, 'r', encoding='utf-8') as f:
        tools_list = json.load(f)

    # 按仓库分组
    repos_tools = defaultdict(list)
    for tool in tools_list:
        source = tool.get("source", "")
        if source:
            repos_tools[source].append(tool)

    stats["total_repos"] = len(repos_tools)
    stats["total_tools"] = len(tools_list)
    print(f"  发现 {stats['total_repos']} 个不同仓库, 共 {stats['total_tools']} 个工具")

    # 加载进度
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r') as f:
            saved = json.load(f)
            stats.update(saved)
        print(f"  加载进度: {stats['processed_repos']}/{stats['total_repos']} 已处理")

    # 检查DeepSeek余额
    balance = check_deepseek_balance()
    print(f"  DeepSeek API余额: {balance}")

    # 处理每个仓库
    print("\n[2/5] 开始爬取仓库...")

    repo_urls = list(repos_tools.keys())
    all_results = {}  # repo_url -> {tool_name: params}

    for i, repo_url in enumerate(repo_urls):
        # 定期汇报
        if (i + 1) % 20 == 0 or i == 0:
            report_progress()

        # 跳过已处理的
        if repo_url in stats.get("repo_results", {}) and stats["repo_results"][repo_url].get("status") == "success":
            continue

        print(f"\n[{i+1}/{len(repo_urls)}] {repo_url}")

        # 解析URL
        match = re.match(r'https?://github\.com/([^/]+)/([^/.#]+)(?:\.git)?(?:/tree/[^/]+(?:/.*)?)?', repo_url)
        if not match:
            print(f"  [SKIP] Invalid URL format")
            continue

        owner, repo = match.groups()
        repo = repo.split('/')[0]  # 防止路径

        # 获取仓库信息
        repo_info = get_repo_info(owner, repo)
        if not repo_info:
            print(f"  [ERROR] Cannot access repo")
            stats["failed_repos"] += 1
            continue

        branch = repo_info["default_branch"]
        print(f"  Branch: {branch}")

        # 分析仓库
        tools_found = analyze_repo(owner, repo, branch)
        print(f"  Found {len(tools_found)} tools")

        all_results[repo_url] = tools_found
        stats["processed_repos"] += 1

        if tools_found:
            stats["repo_results"][repo_url] = {"status": "success", "tools_found": len(tools_found)}
        else:
            stats["repo_results"][repo_url] = {"status": "no_tools", "tools_found": 0}

        # 每10个保存一次
        if (i + 1) % 10 == 0:
            with open(PROGRESS_FILE, 'w') as f:
                json.dump(stats, f, indent=2)

    # 匹配工具
    print("\n[3/5] 匹配工具参数...")

    updated_tools = []
    matched = 0

    for tool in tools_list:
        source = tool.get("source", "")
        tool_name = tool.get("name", "")
        norm_tool = normalize_name(tool_name)

        found = False
        if source in all_results and all_results[source]:
            for found_name, found_info in all_results[source].items():
                norm_found = normalize_name(found_name)
                if norm_tool == norm_found or norm_tool in norm_found or norm_found in norm_tool:
                    tool["param"] = found_info.get("params", [])
                    matched += 1
                    found = True
                    break

        updated_tools.append(tool)

    stats["matched_tools"] = matched
    stats["local_matched"] = matched

    # 保存
    print(f"\n[4/5] 保存结果...")
    print(f"  成功匹配 {matched} 个工具参数")

    with open(TOOLS_JSON, 'w', encoding='utf-8') as f:
        json.dump(updated_tools, f, ensure_ascii=False, indent=2)

    with open(OUTPUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(updated_tools, f, ensure_ascii=False, indent=2)

    # 最终汇报
    print("\n[5/5] 完成!")
    report_progress()

    print(f"结果已保存到 {TOOLS_JSON}")
    print(f"备份保存在 {OUTPUT_JSON}")

if __name__ == "__main__":
    main()
