#!/usr/bin/env python3
"""
MCP Server 工具参数提取脚本
基于 extract_all_tools.py 的 GitHub Tree API + 源码正则解析
增量模式：只补全 tools_extracted.json 中缺失 param 字段的工具
"""

import os
import re
import json
import time
import requests
from pathlib import Path
from typing import Dict, List, Optional
from collections import defaultdict
from urllib.parse import urlparse
import base64

# 自动加载.env
_env_file = os.path.join(os.path.dirname(__file__), '.env')
if os.path.exists(_env_file):
    with open(_env_file) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k, v)

GITHUB_TOKEN = os.environ.get('GITHUB_TOKEN', '')
DEEPSEEK_API_KEY = os.environ.get('DEEPSEEK_API_KEY', '')

HEADERS = {
    'Accept': 'application/vnd.github.v3+json',
    'User-Agent': 'MCP-Tool-Extractor'
}
if GITHUB_TOKEN:
    HEADERS['Authorization'] = f'token {GITHUB_TOKEN}'

CODE_EXTS = {'.py', '.ts', '.js', '.jsx', '.tsx'}

# ========== 进度统计 ==========
stats = {
    'total_repos': 0, 'total_tools': 0,
    'processed_repos': 0, 'tools_with_params': 0,
    'failed_repos': 0, 'skipped_repos': 0,
    'rate_limit_hit': 0,
    'start_time': time.time(),
    'last_report_time': 0,
}


def check_deepseek_balance():
    if not DEEPSEEK_API_KEY:
        return None
    try:
        resp = requests.get(
            'https://api.deepseek.com/user/balance',
            headers={'Authorization': f'Bearer {DEEPSEEK_API_KEY}'},
            timeout=10
        )
        if resp.status_code == 200:
            for item in resp.json().get('data', []):
                if item.get('currency') == 'CNY':
                    return float(item.get('total_balance', 0))
    except:
        pass
    return None


def github_request(url: str, max_retries: int = 3) -> Optional[Dict]:
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=30)
            if resp.status_code == 200:
                return resp.json()
            elif resp.status_code == 403:
                stats['rate_limit_hit'] += 1
                rst = int(resp.headers.get('X-RateLimit-Reset', 0))
                wait = min(180, max(rst - time.time(), 0) + 5)
                print(f"[Rate Limit] 等待 {wait:.0f}s...")
                time.sleep(wait)
            elif resp.status_code == 404:
                return None
            elif attempt < max_retries - 1:
                time.sleep(2 ** attempt)
        except Exception:
            if attempt < max_retries - 1:
                time.sleep(2 ** attempt)
    return None


def get_file_content(owner: str, repo: str, path: str, branch: str) -> Optional[str]:
    url = f'https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={branch}'
    data = github_request(url)
    if not data:
        return None
    if 'content' in data and data.get('encoding') == 'base64':
        return base64.b64decode(data['content']).decode('utf-8', errors='ignore')
    return None


def get_all_files(owner: str, repo: str):
    """使用 Git Tree API 获取所有代码文件"""
    repo_info = github_request(f'https://api.github.com/repos/{owner}/{repo}')
    if not repo_info:
        return [], None
    branch = repo_info.get('default_branch', 'main')
    tree = github_request(f'https://api.github.com/repos/{owner}/{repo}/git/trees/{branch}?recursive=1')
    if not tree:
        return [], branch
    files = []
    skip = ('node_modules/', '__pycache__/', '.venv/', 'venv/', 'vendor/',
            'dist/', 'build/', '.git/', 'coverage/', '.next/', '.yarn/',
            '.pnpm/', 'thumbnail/', 'assets/', 'static/', 'public/',
            '.github/', '.vscode/')
    for item in tree.get('tree', []):
        if item.get('type') != 'blob':
            continue
        path = item.get('path', '')
        if any(path.startswith(p) for p in skip):
            continue
        size = item.get('size', 0)
        if size > 300000:  # 跳过 > 300KB 的大文件
            continue
        ext = Path(path).suffix.lower()
        if ext in CODE_EXTS:
            # 关键字优先级排序
            priority = 0
            name_lower = path.lower()
            if any(k in name_lower for k in ['tool', 'schema', 'server', 'mcp', 'handler']):
                priority = 1
            elif any(k in name_lower for k in ['index', 'main', '__init__']):
                priority = 2
            files.append({'path': path, 'ext': ext, 'priority': priority, 'size': size})
    # 按优先级排序，优先处理关键文件
    files.sort(key=lambda f: f['priority'])
    return files, branch


# ========== 参数提取核心 ==========

def map_zod_type(zt: str) -> str:
    return {
        'string': 'string', 'number': 'number', 'integer': 'integer',
        'boolean': 'boolean', 'array': 'array', 'object': 'object',
        'date': 'string', 'enum': 'string', 'literal': 'string',
        'any': 'any', 'void': 'null', 'undefined': 'null',
    }.get(zt.lower(), zt)


def parse_zod_schema(body: str) -> List[Dict]:
    """解析 Zod object schema 体中的所有参数字段"""
    params = []
    pos = 0
    while pos < len(body):
        # 注意：必须用不同的变量名，避免遮蔽外层循环变量 m
        param_match = re.search(r'(\w+)\s*:\s*z\.(\w+)', body[pos:])
        if not param_match:
            break
        pname, ptype = param_match.group(1), param_match.group(2)
        rest_start = pos + param_match.end()
        rest = body[rest_start:rest_start + 500]
        param = {"name": pname, "type": map_zod_type(ptype)}
        param["required"] = ('.optional()' not in rest[:100] and
                             '.nullish()' not in rest[:100] and
                             '.default(' not in rest[:100])
        desc_m = re.search(r"\.describe\s*\(\s*['\"]([^'\"]*)['\"]", rest)
        if desc_m:
            param["description"] = desc_m.group(1)
        default_m = re.search(r'\.default\s*\(\s*([^)]+)\s*\)', rest)
        if default_m:
            param["default"] = default_m.group(1).strip()
        params.append(param)
        pos = rest_start
    return params


def parse_py_args(args_str: str) -> List[Dict]:
    """解析 Python 函数参数定义"""
    params = []
    args_str = re.sub(r'\bself\b,?\s*', '', args_str).strip().rstrip(',')
    if not args_str:
        return params
    args = []
    depth, current = 0, ""
    for c in args_str:
        if c in '([{<':
            depth += 1
            current += c
        elif c in ')]}>':
            depth -= 1
            current += c
        elif c == ',' and depth == 0:
            if current.strip():
                args.append(current.strip())
            current = ""
        else:
            current += c
    if current.strip():
        args.append(current.strip())

    for arg in args:
        m = re.match(r'(\w+)\s*:\s*(\w+)\s*(?:=\s*(.+))?$', arg.strip())
        if m:
            name, ptype, default = m.groups()
            p = {"name": name, "type": ptype, "required": default is None}
            if default:
                p["default"] = default.strip()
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


def extract_from_ts(content: str) -> Dict[str, Dict]:
    """从 TypeScript/JS 代码提取工具及其参数"""
    all_tools = {}

    # 1. 提取所有 Zod schemas
    schemas = {}
    for m in re.finditer(r'const\s+(\w+Schema)\s*=\s*z\.object\s*\(', content):
        sname = m.group(1)
        start = m.end()
        depth, end = 0, start
        for i in range(start, min(start + 20000, len(content))):
            if content[i] == '{':
                depth += 1
            elif content[i] == '}':
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end > start:
            schemas[sname] = parse_zod_schema(content[start:end])

    if not schemas:
        return {}

    # 2. 提取 ToolName 枚举映射
    tool_enum = {}
    for m in re.finditer(r'enum\s+(?:ToolName|ToolNames|Tools)\s*\{([^}]+)\}', content, re.DOTALL):
        for em in re.finditer(r'(\w+)\s*=\s*[\'"]([\w.-]+)[\'"]', m.group(1)):
            tool_enum[em.group(1)] = em.group(2)
            tool_enum[em.group(2)] = em.group(1)
    # const pattern
    for m in re.finditer(r'const\s+(?:ToolName|ToolNames|Tools)\s*=\s*\{([^}]+)\}\s*as\s+const', content, re.DOTALL):
        for em in re.finditer(r'(\w+)\s*:\s*[\'"]([\w.-]+)[\'"]', m.group(1)):
            tool_enum[em.group(1)] = em.group(2)
            tool_enum[em.group(2)] = em.group(1)

    # 3. 从 setRequestHandler(ListToolsRequestSchema, ...) 中提取工具
    # 这是 MCP SDK 标准模式：name: ToolName.XXX, description: "...", inputSchema: zodToJsonSchema(...)
    set_pos = content.find('setRequestHandler')
    if set_pos >= 0:
        section = content[set_pos:]
        for nm in re.finditer(r'\bname\s*:\s*([^\s,}]+)', section):
            raw_name = nm.group(1).strip()
            # 解析枚举引用：ToolName.GET_CONTROLLER_STATUS -> get_controller_status
            if '.' in raw_name:
                enum_key = raw_name.split('.')[-1]
                tool_name = tool_enum.get(enum_key, enum_key.lower().replace('_', '-'))
            else:
                tool_name = raw_name.strip("'\"")

            rest = section[nm.start():nm.start() + 1000]
            schema_m = re.search(r'inputSchema\s*:\s*zodToJsonSchema\s*\(\s*(\w+Schema)\s*\)', rest)
            desc_m = re.search(r"description\s*:\s*['\"]([^'\"]*)['\"]", rest)
            schema_name = schema_m.group(1) if schema_m else None
            params = schemas.get(schema_name, []) if schema_name else []
            desc = desc_m.group(1) if desc_m else ''

            if tool_name not in all_tools or (not all_tools[tool_name]['params'] and params):
                all_tools[tool_name] = {'params': params, 'description': desc}

    # 4. server.tool / mcp.tool("name", ...) 模式
    for m in re.finditer(r'(?:server|mcp)\.tool\s*\(\s*[\'"]([\w][\w-]*)[\'"]', content):
        tool_name = m.group(1)
        if tool_name in all_tools:
            continue
        start = m.end()
        chunk = content[start:start + 600]
        sm = re.search(r'(?:inputSchema|parameters)\s*:\s*(\w+Schema)', chunk)
        if sm and sm.group(1) in schemas:
            all_tools[tool_name] = {'params': schemas[sm.group(1)], 'description': ''}
        else:
            all_tools[tool_name] = {'params': [], 'description': ''}

    return all_tools


def parse_py_inputschema(schema_str: str) -> List[Dict]:
    """从 Python inputSchema dict 字符串解析参数（使用 JSON 解析）"""
    params = []
    try:
        # Python允许尾随逗号，JSON不允许，需要预处理
        clean = re.sub(r',\s*([\]}])', r'\1', schema_str)
        # 提取 { ... } 块并用 json 解析
        depth, start, end = 0, None, None
        for i, c in enumerate(clean):
            if c in '{(':
                if start is None:
                    start = i
                depth += 1
            elif c in '})':
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        if start is None or end is None:
            return []
        json_str = clean[start:end]
        schema = json.loads(json_str)
        props = schema.get('properties', {})
        required = set(schema.get('required', []))
        for pname, pinfo in props.items():
            if isinstance(pinfo, dict):
                p = {
                    "name": pname,
                    "type": pinfo.get('type', 'any'),
                    "required": pname in required
                }
                if 'description' in pinfo:
                    p["description"] = pinfo['description']
                if 'default' in pinfo:
                    p["default"] = pinfo['default']
                params.append(p)
    except (json.JSONDecodeError, ValueError, KeyError):
        pass
    return params


def extract_from_py(content: str) -> Dict[str, Dict]:
    """从 Python 代码提取工具及其参数"""
    tools = {}

    # 模式1: @server.tool("name") + def func(args)
    for m in re.finditer(r'@server\.tool\s*\(\s*[\'"](\w[\w-]*)[\'"]\s*\)', content):
        tool_name = m.group(1)
        pos = m.start()
        chunk = content[pos:pos + 500]
        fm = re.search(r'(?:async\s+)?def\s+\w+\s*\(([^)]*)\)', chunk)
        if fm:
            dm = re.search(r'["\']description["\']\s*[:=]\s*["\']([^"\']+)["\']', chunk)
            tools[tool_name] = {
                "params": parse_py_args(fm.group(1)),
                "description": dm.group(1) if dm else ""
            }

    # 模式2: @mcp.tool("name") + def func(args)
    for m in re.finditer(r'@mcp\.tool\s*\(\s*[\'"](\w[\w-]*)[\'"]\s*\)', content):
        tool_name = m.group(1)
        pos = m.start()
        chunk = content[pos:pos + 500]
        fm = re.search(r'(?:async\s+)?def\s+\w+\s*\(([^)]*)\)', chunk)
        if fm:
            tools[tool_name] = {"params": parse_py_args(fm.group(1)), "description": ""}

    # 模式3: @tool(name="name") + def func(args)
    for m in re.finditer(r'@tool\s*\(\s*name\s*=\s*["\'](\w[\w-]*)["\']', content):
        tool_name = m.group(1)
        pos = m.start()
        chunk = content[pos:pos + 500]
        fm = re.search(r'(?:async\s+)?def\s+\w+\s*\(([^)]*)\)', chunk)
        if fm:
            tools[tool_name] = {"params": parse_py_args(fm.group(1)), "description": ""}

    # 模式4: Tool(name="xxx", inputSchema={...}) 直接定义 (不需要装饰器)
    for m in re.finditer(r'Tool\s*\(\s*name\s*=\s*["\'](\w[\w-]*)["\']', content):
        tool_name = m.group(1)
        if tool_name in tools:
            continue
        start = m.start()
        # 找这个 Tool(...) 块的结束
        depth = 0
        end = start
        for i in range(start, min(start + 3000, len(content))):
            if content[i] in '([{':
                depth += 1
            elif content[i] in ')]}':
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        block = content[start:end]
        desc_m = re.search(r'description\s*=\s*["\']([^"\']+)["\']', block)
        schema_m = re.search(r'inputSchema\s*=\s*(\{[^;]+\})', block, re.DOTALL)
        params = []
        if schema_m:
            params = parse_py_inputschema(schema_m.group(1))
        tools[tool_name] = {
            "params": params,
            "description": desc_m.group(1) if desc_m else ""
        }

    return tools


def extract_from_content(content: str, ext: str) -> Dict[str, Dict]:
    """根据文件类型提取工具"""
    if ext in {'.ts', '.tsx', '.js', '.jsx', '.mjs', '.mts'}:
        return extract_from_ts(content)
    elif ext == '.py':
        return extract_from_py(content)
    return {}


def normalize(name: str) -> str:
    return re.sub(r'[-_]', '', name.lower())


def match_params(tools_in_repo: Dict, target: str) -> List[Dict]:
    """模糊匹配目标工具名，返回参数列表"""
    norm_target = normalize(target)
    for repo_name, info in tools_in_repo.items():
        norm_repo = normalize(repo_name)
        if (norm_target == norm_repo or
                norm_target in norm_repo or
                norm_repo in norm_target):
            if info.get('params'):
                return info['params']
    return []


def report_progress():
    elapsed = time.time() - stats['start_time']
    rate = stats['processed_repos'] / elapsed if elapsed > 0 else 0
    eta = (len(stats.get('repos_need_process', [])) - stats['processed_repos']) / rate / 60 if rate > 0 else 0

    balance_info = ""
    balance = check_deepseek_balance()
    if balance is not None:
        balance_info = f" | DeepSeek余额: ¥{balance:.2f}"
    else:
        balance_info = " | DeepSeek: 未配置"

    print()
    print("=" * 80)
    print(f"  进度汇报 - {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 80)
    print(f"  仓库: {stats['processed_repos']}/{len(stats.get('repos_need_process', []))} "
          f"({100*stats['processed_repos']/max(1,len(stats.get('repos_need_process', []))):.1f}%)")
    print(f"  速率: {rate:.2f} repos/s | 预计剩余: {eta:.1f} min")
    print(f"  已有参数工具: {stats['tools_with_params']}/{stats['total_tools']} "
          f"({100*stats['tools_with_params']/max(1,stats['total_tools']):.1f}%)")
    print(f"  跳过: {stats['skipped_repos']} | 失败: {stats['failed_repos']} | Rate Limit: {stats['rate_limit_hit']}{balance_info}")
    print("=" * 80)
    print()


# ========== 主流程 ==========

def main():
    global stats

    print("=" * 80)
    print("  MCP 工具参数回源提取系统")
    print("  GitHub Tree API + 源码正则解析，纯本地提取，无需 LLM")
    print("=" * 80)

    # 加载现有工具数据
    print("\n[1/4] 加载工具数据...")
    with open('tools_extracted.json', 'r', encoding='utf-8') as f:
        all_tools = json.load(f)

    # 按仓库分组
    repos_tools = defaultdict(list)
    for tool in all_tools:
        src = tool.get('source', '')
        if src:
            repos_tools[src].append(tool)

    stats['total_repos'] = len(repos_tools)
    stats['total_tools'] = len(all_tools)

    # 统计已有参数的工具
    already_has = sum(1 for t in all_tools if t.get('param'))
    stats['tools_with_params'] = already_has

    # 需要处理的仓库
    repos_need = [
        url for url, tools in repos_tools.items()
        if any(not t.get('param') for t in tools)
    ]
    stats['repos_need_process'] = repos_need

    print(f"  仓库: {stats['total_repos']}, 工具: {stats['total_tools']}")
    print(f"  已有参数: {already_has}, 需要处理: {len(repos_need)} 仓库")

    # 初始余额检查
    print("\n[2/4] 初始化...")
    balance = check_deepseek_balance()
    if balance is not None:
        print(f"  DeepSeek 余额: ¥{balance:.2f}")
    else:
        print("  DeepSeek API: 未配置（纯本地提取，不影响）")

    print(f"\n[3/4] 开始爬取 {len(repos_need)} 个仓库...")
    stats['start_time'] = time.time()
    stats['last_report_time'] = time.time()
    report_interval = 15

    for i, repo_url in enumerate(repos_need):
        repo_list = repos_tools[repo_url]
        needs = [t for t in repo_list if not t.get('param')]
        if not needs:
            stats['skipped_repos'] += 1
            continue

        parsed = urlparse(repo_url)
        parts = parsed.path.strip('/').split('/')
        if len(parts) < 2:
            stats['failed_repos'] += 1
            continue
        owner, repo = parts[0], parts[1].replace('.git', '')

        files, branch = get_all_files(owner, repo)
        if not files:
            stats['failed_repos'] += 1
            print(f"  [{i+1}/{len(repos_need)}] {owner}/{repo}: 无代码文件")
            continue

        tools_in_repo = {}
        repo_start = time.time()
        for f in files:
            # 单仓库超时保护（最多60秒）
            if time.time() - repo_start > 60:
                break
            content = get_file_content(owner, repo, f['path'], branch)
            if not content or len(content) < 100:
                continue
            extracted = extract_from_content(content, f['ext'])
            for name, info in extracted.items():
                if name not in tools_in_repo or (not tools_in_repo[name]['params'] and info['params']):
                    tools_in_repo[name] = info

            # 进度提示（每20个文件）
            if (len(tools_in_repo) > 0 and
                    len([x for x in files if x['path'] == f['path']]) == 1 and
                    files.index(f) > 0 and files.index(f) % 20 == 0):
                print(f"    [处理到 {files.index(f)+1}/{len(files)} 个文件, {len(tools_in_repo)} 工具已找到]")

        matched = 0
        for tool in needs:
            params = match_params(tools_in_repo, tool.get('name', ''))
            if params:
                tool['param'] = params
                matched += 1
                stats['tools_with_params'] += 1

        stats['processed_repos'] += 1

        elapsed_repo = time.time() - repo_start
        if matched > 0:
            print(f"  [{i+1}/{len(repos_need)}] {owner}/{repo}: "
                  f"{len(tools_in_repo)} 工具, 匹配 {matched}/{len(needs)} 参数 ({elapsed_repo:.0f}s)")
        elif len(tools_in_repo) > 0:
            print(f"  [{i+1}/{len(repos_need)}] {owner}/{repo}: "
                  f"{len(tools_in_repo)} 工具, 0 匹配 ({elapsed_repo:.0f}s)")
        else:
            print(f"  [{i+1}/{len(repos_need)}] {owner}/{repo}: 无工具定义 ({elapsed_repo:.0f}s)")

        # 动态汇报
        now = time.time()
        if now - stats['last_report_time'] >= report_interval:
            report_progress()
            stats['last_report_time'] = now
            if stats['processed_repos'] > 0:
                elapsed = now - stats['start_time']
                actual_rate = stats['processed_repos'] / elapsed
                if actual_rate < 0.5:
                    report_interval = 60
                elif actual_rate < 2:
                    report_interval = 30
                else:
                    report_interval = 15
            if stats['processed_repos'] % 10 == 0:
                with open('tools_extracted.json', 'w', encoding='utf-8') as f:
                    json.dump(all_tools, f, ensure_ascii=False, indent=2)

        time.sleep(0.3)

    # 保存
    print("\n[4/4] 保存结果...")
    with open('tools_extracted.json', 'w', encoding='utf-8') as f:
        json.dump(all_tools, f, ensure_ascii=False, indent=2)

    # 最终汇报
    elapsed = time.time() - stats['start_time']
    final_has = sum(1 for t in all_tools if t.get('param'))
    print()
    print("=" * 80)
    print("  完成!")
    print(f"  处理仓库: {stats['processed_repos']}/{len(repos_need)}")
    print(f"  已有参数工具: {already_has} -> {final_has} (+{final_has - already_has})")
    print(f"  总耗时: {elapsed:.0f}s ({elapsed/60:.1f} min)")
    print(f"  平均速率: {stats['processed_repos']/max(1,elapsed):.2f} repos/s")
    print("=" * 80)


if __name__ == '__main__':
    main()
