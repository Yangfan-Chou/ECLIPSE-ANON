#!/usr/bin/env python3
"""
MCP Tool参数回源爬取脚本
根据tools_extracted.json中记录的source信息，从GitHub仓库爬取真实参数
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))


import json
import os
import re
import subprocess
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
WORK_DIR = f"{ECLIPSE_ROOT}/toolkit/repos_cache"
PROGRESS_FILE = f"{ECLIPSE_ROOT}/toolkit/crawl_progress.json"
OUTPUT_JSON = f"{ECLIPSE_ROOT}/toolkit/tools_with_params.json"
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "YOUR_GITHUB_TOKEN")
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "YOUR_DEEPSEEK_API_KEY")

# DeepSeek API基础URL
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")

# 进度统计
stats = {
    "total_repos": 0,
    "total_tools": 0,
    "processed_repos": 0,
    "processed_tools": 0,
    "matched_tools": 0,
    "failed_repos": 0,
    "start_time": time.time(),
    "last_report_time": time.time(),
    "repo_results": {}
}

stats_lock = Lock()

def github_api_request(url):
    """使用GitHub API请求数据"""
    headers = {
        "Authorization": f"token {GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "MCP-Tool-Crawler/1.0"
    }

    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        if e.code == 403:
            # Rate limit exceeded
            print(f"[WARNING] GitHub API rate limit hit. Waiting 60s...")
            time.sleep(60)
            return github_api_request(url)
        return None
    except Exception as e:
        print(f"[ERROR] GitHub API error for {url}: {e}")
        return None

def get_repo_default_branch(owner, repo):
    """获取仓库默认分支"""
    url = f"https://api.github.com/repos/{owner}/{repo}"
    data = github_api_request(url)
    if data:
        return data.get("default_branch", "main")
    return "main"

def get_file_content(owner, repo, branch, file_path):
    """获取文件内容（Base64编码）"""
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{file_path}?ref={branch}"
    data = github_api_request(url)
    if data and "content" in data:
        import base64
        return base64.b64decode(data["content"]).decode('utf-8', errors='ignore')
    return None

def list_repo_files(owner, repo, branch, path=""):
    """列出仓库中的文件"""
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={branch}"
    data = github_api_request(url)
    if data:
        if isinstance(data, list):
            return data
        elif isinstance(data, dict) and data.get("type") == "file":
            return [data]
    return []

def find_mcp_source_files(owner, repo, branch):
    """查找MCP相关的源代码文件"""
    mcp_patterns = [
        r"mcp.*server.*\.py$",
        r"mcp.*server.*\.ts$",
        r"mcp.*server.*\.js$",
        r"server\.py$",
        r"server\.ts$",
        r"server\.js$",
        r"index\.py$",
        r"index\.ts$",
    ]

    # 常见MCP相关目录
    mcp_dirs = ["mcp", "src", "src/mcp", "packages", "src/server"]

    files_to_check = []

    # 先列出根目录
    root_files = list_repo_files(owner, repo, branch)
    for f in root_files:
        if f.get("type") == "file":
            name = f.get("name", "")
            if any(re.search(p, name, re.I) for p in mcp_patterns):
                files_to_check.append(f)

    # 检查常见目录
    for dir_path in mcp_dirs:
        try:
            dir_files = list_repo_files(owner, repo, branch, dir_path)
            for f in dir_files:
                if f.get("type") == "file":
                    name = f.get("name", "")
                    ext = name.split('.')[-1] if '.' in name else ''
                    if ext in ['py', 'ts', 'js', 'tsx', 'jsx']:
                        files_to_check.append(f)
                elif f.get("type") == "dir":
                    # 递归检查子目录
                    sub_files = list_repo_files(owner, repo, branch, f.get("path", ""))
                    for sf in sub_files:
                        if sf.get("type") == "file":
                            name = sf.get("name", "")
                            ext = name.split('.')[-1] if '.' in name else ''
                            if ext in ['py', 'ts', 'js', 'tsx', 'jsx']:
                                files_to_check.append(sf)
        except Exception:
            pass

    return files_to_check

def parse_python_mcp_tools(content, filename):
    """解析Python MCP server中的工具定义"""
    tools = {}

    # 匹配 @server.tool() 装饰器模式
    tool_patterns = [
        r'@server\.tool\(["\']?([^"\']+)["\']?\s*\)[\s\n]+(?:async\s+)?def\s+(\w+)\s*\([^)]*\)\s*(?:->\s*[^:]+)?:',
        r'@server\.tool\([^)]\)[\s\n]+(?:async\s+)?def\s+(\w+)\s*\([^)]*\)\s*(?:->\s*[^:]+)?:',
        r'def\s+(\w+)\s*\([^)]*\)\s*:\s*\n[^}]*?@tool',
    ]

    # 匹配函数定义的参数
    param_pattern = r'(\w+)\s*:\s*(\w+)\s*(?:=\s*([^,\)]+))?'

    # 匹配 description
    desc_pattern = r'["\']description["\']\s*:\s*["\']([^"\']+)["\']'

    lines = content.split('\n')
    current_tool = None
    current_params = []
    current_desc = ""

    for i, line in enumerate(lines):
        # 检查是否有tool装饰器
        tool_match = re.search(r'@server\.tool\(["\']?([^"\']+)["\']?\s*\)', line)
        if tool_match:
            if current_tool:
                tools[current_tool] = {"params": current_params, "description": current_desc}
            tool_name = tool_match.group(1) if tool_match.group(1) else None
            if not tool_name:
                # 尝试从接下来的函数定义中获取
                for j in range(i+1, min(i+5, len(lines))):
                    func_match = re.search(r'def\s+(\w+)\s*\(', lines[j])
                    if func_match:
                        tool_name = func_match.group(1)
                        break
            if tool_name:
                current_tool = tool_name
                current_params = []
                current_desc = ""

        # 匹配函数定义中的参数
        if current_tool:
            func_match = re.search(r'def\s+' + re.escape(current_tool) + r'\s*\((.*?)\)', line)
            if func_match:
                params_str = func_match.group(1)
                if params_str.strip() and params_str.strip() != 'self':
                    for param_match in re.finditer(r'(\w+)\s*:\s*([^,=]+)(?:\s*=\s*([^,]+))?', params_str):
                        pname = param_match.group(1)
                        ptype = param_match.group(2).strip()
                        pdefault = param_match.group(3)
                        if pname not in ['self', 'cls']:
                            param_info = {"name": pname, "type": ptype}
                            if pdefault:
                                param_info["default"] = pdefault.strip()
                            current_params.append(param_info)

            # 提取description
            desc_match = re.search(r'["\']description["\']\s*[:=]\s*["\']([^"\']+)["\']', line)
            if desc_match:
                current_desc = desc_match.group(1)

            # 如果遇到新的@server.tool或文件结束，保存当前工具
            if i > 0 and current_tool:
                next_line = lines[i-1] if i > 0 else ""
                if '@server.tool' in next_line or i == len(lines) - 1:
                    if current_tool not in tools:
                        tools[current_tool] = {"params": current_params, "description": current_desc}

    if current_tool and current_tool not in tools:
        tools[current_tool] = {"params": current_params, "description": current_desc}

    return tools

def parse_typescript_mcp_tools(content, filename):
    """解析TypeScript/JavaScript MCP server中的工具定义"""
    tools = {}

    # 匹配 TypeScript 中的工具定义
    # 1. server.tool("name", ...)
    # 2. { name: "tool_name", description: "...", parameters: ... }
    # 3. @Tool() decorator

    # 模式1: server.tool("name", ...) 或 mcp.tool(...)
    pattern1 = r'(?:server|mcp)\.tool\s*\(\s*["\'](\w+)["\']\s*,\s*(?:async\s+)?\([^)]*\)\s*=>\s*\{[^}]*?parameters:\s*\{([^}]*?)\}[^}]*?\}'

    # 模式2: { name: "xxx", description: "xxx", inputSchema: ... }
    pattern2 = r'name\s*:\s*["\'](\w+)["\']\s*,\s*description\s*:\s*["\']([^"\']*)["\']\s*,\s*(?:inputSchema|parameters)\s*:\s*\{([^}]*?)\}'

    # 模式3: 更通用的 tool 定义
    pattern3 = r'(?:tool|function)\s*\(\s*["\'](\w+)["\']'

    lines = content.split('\n')

    # 提取参数
    param_pattern = r'(\w+)\s*\??:\s*(\w+)\s*(?:\|?\s*\w+)*'

    # 查找所有工具名称和参数
    current_tool = None
    current_params = []

    for i, line in enumerate(lines):
        # 查找 server.tool("tool_name", ...)
        match = re.search(r'(?:server|mcp)\.tool\s*\(\s*["\'](\w+)["\']', line)
        if match:
            tool_name = match.group(1)
            current_tool = tool_name
            current_params = []

            # 查找接下来的参数定义
            for j in range(i, min(i+50, len(lines))):
                param_line = lines[j]
                # 查找 inputSchema 或 parameters
                if 'inputSchema' in param_line or 'parameters' in param_line:
                    # 提取参数块
                    param_match = re.search(r'(?:inputSchema|parameters)\s*:\s*\{([^}]+)\}', param_line)
                    if param_match:
                        param_block = param_match.group(1)
                        for pm in re.finditer(r'(\w+)\s*:', param_block):
                            current_params.append({"name": pm.group(1), "type": "any"})
                    break

            if current_tool:
                tools[current_tool] = {"params": current_params, "description": ""}

        # 查找对象定义的工具 { name: "xxx", ... }
        match = re.search(r'name\s*:\s*["\'](\w+)["\']\s*,\s*description\s*:\s*["\']([^"\']*)["\']', line)
        if match and not current_tool:
            tool_name = match.group(1)
            desc = match.group(2)
            tools[tool_name] = {"params": [], "description": desc}

            # 尝试找到对应的参数定义
            for j in range(i, min(i+30, len(lines))):
                param_line = lines[j]
                if 'properties' in param_line or 'inputSchema' in param_line:
                    param_match = re.search(r'properties\s*:\s*\{([^}]+)\}', param_line)
                    if param_match:
                        prop_block = param_match.group(1)
                        for pm in re.finditer(r'(\w+)\s*:', prop_block):
                            tools[tool_name]["params"].append({"name": pm.group(1), "type": "any"})
                    break

    return tools

def analyze_repo_for_tools(owner, repo, branch):
    """分析仓库以提取工具参数"""
    print(f"[INFO] Analyzing repo: {owner}/{repo} (branch: {branch})")

    tools_found = {}

    # 查找源代码文件
    source_files = find_mcp_source_files(owner, repo, branch)

    for sf in source_files[:10]:  # 限制每个仓库分析的文件数
        try:
            file_path = sf.get("path", "")
            print(f"  Checking file: {file_path}")

            content = get_file_content(owner, repo, branch, file_path)
            if not content:
                continue

            ext = file_path.split('.')[-1] if '.' in file_path else ''

            if ext == 'py':
                parsed = parse_python_mcp_tools(content, file_path)
                tools_found.update(parsed)
            elif ext in ['ts', 'tsx', 'js', 'jsx']:
                parsed = parse_typescript_mcp_tools(content, file_path)
                tools_found.update(parsed)

        except Exception as e:
            print(f"  [ERROR] Failed to analyze {file_path}: {e}")
            continue

    print(f"  [RESULT] Found {len(tools_found)} tools in {owner}/{repo}")
    return tools_found

def normalize_tool_name(name):
    """规范化工具名称以便匹配"""
    # 转换为小写，移除下划线和连字符
    return re.sub(r'[-_]', '', name.lower())

def match_and_update_tools(tools_found, tools_list, repo_url):
    """将找到的工具参数与原始工具列表匹配"""
    matched = []
    unmatched = []

    # 建立快速查找字典
    tools_lookup = {}
    for t in tools_list:
        norm_name = normalize_tool_name(t.get("name", ""))
        if norm_name not in tools_lookup:
            tools_lookup[norm_name] = []
        tools_lookup[norm_name].append(t)

    # 匹配找到的工具
    for tool_name, tool_info in tools_found.items():
        norm_name = normalize_tool_name(tool_name)

        if norm_name in tools_lookup:
            for t in tools_lookup[norm_name]:
                if t.get("source") == repo_url:
                    matched.append({
                        "tool": t,
                        "params": tool_info["params"],
                        "matched_by": "exact"
                    })
        else:
            # 尝试模糊匹配
            for t in tools_list:
                if t.get("source") == repo_url:
                    t_norm = normalize_tool_name(t.get("name", ""))
                    # 检查是否包含关系
                    if norm_name in t_norm or t_norm in norm_name:
                        matched.append({
                            "tool": t,
                            "params": tool_info["params"],
                            "matched_by": "fuzzy"
                        })
                        break

    return matched

def check_deepseek_balance():
    """检查DeepSeek API余额"""
    try:
        import urllib.request
        import urllib.parse

        url = f"{DEEPSEEK_BASE_URL}/v1/user/balance"
        headers = {
            "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
            "Content-Type": "application/json"
        }

        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode('utf-8'))
            if "data" in data:
                for balance in data["data"]:
                    if balance.get("currency", "").lower() == "cny":
                        return f"{balance.get('total_balance', 'N/A')} CNY"
            return "N/A"
    except Exception as e:
        return f"Error: {e}"

def process_single_repo(repo_url, tools_in_repo):
    """处理单个仓库"""
    global stats

    try:
        # 解析URL获取owner和repo
        # URL格式: https://github.com/owner/repo 或 https://github.com/owner/repo/tree/branch 或带子路径
        match = re.match(r'https?://github\.com/([^/]+)/([^/]+)(?:\.git)?(?:/tree/[^/]+(?:/.*)?)?', repo_url)
        if not match:
            print(f"[ERROR] Invalid repo URL: {repo_url}")
            return {}

        owner = match.group(1)
        repo = match.group(2)
        # 移除可能的.git后缀
        repo = repo.replace('.git', '')

        # 获取默认分支
        branch = get_repo_default_branch(owner, repo)

        # 分析仓库
        tools_found = analyze_repo_for_tools(owner, repo, branch)

        with stats_lock:
            stats["processed_repos"] += 1
            stats["repo_results"][repo_url] = {
                "status": "success",
                "tools_found": len(tools_found)
            }

        return tools_found

    except Exception as e:
        print(f"[ERROR] Failed to process {repo_url}: {e}")
        with stats_lock:
            stats["failed_repos"] += 1
            stats["repo_results"][repo_url] = {
                "status": "failed",
                "error": str(e)
            }
        return {}

def load_progress():
    """加载进度"""
    if os.path.exists(PROGRESS_FILE):
        with open(PROGRESS_FILE, 'r') as f:
            return json.load(f)
    return {}

def save_progress():
    """保存进度"""
    with open(PROGRESS_FILE, 'w') as f:
        json.dump(stats, f, indent=2)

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
    print(f"已处理仓库: {stats['processed_repos']} ({100*stats['processed_repos']/stats['total_repos']:.1f}%)")
    print(f"已匹配工具: {stats['matched_tools']}")
    print(f"失败仓库: {stats['failed_repos']}")
    print(f"处理速率: {rate:.2f} repos/sec")
    print(f"预计剩余时间: {eta/60:.1f} 分钟")
    print(f"DeepSeek API余额: {balance}")
    print("="*80 + "\n")

    stats["last_report_time"] = time.time()

def main():
    global stats

    print("="*80)
    print("MCP工具参数回源爬取系统")
    print("="*80)

    # 确保工作目录存在
    os.makedirs(WORK_DIR, exist_ok=True)

    # 加载原始工具数据
    print("\n[1/5] 加载工具数据...")
    with open(TOOLS_JSON, 'r', encoding='utf-8') as f:
        tools_list = json.load(f)

    # 按仓库分组
    print("[2/5] 按仓库分组工具...")
    repos_tools = defaultdict(list)
    for tool in tools_list:
        source = tool.get("source", "")
        if source:
            repos_tools[source].append(tool)

    stats["total_repos"] = len(repos_tools)
    stats["total_tools"] = len(tools_list)

    print(f"  发现 {stats['total_repos']} 个不同仓库, 共 {stats['total_tools']} 个工具")

    # 加载进度
    progress = load_progress()
    if progress:
        print(f"[3/5] 加载进度: {progress.get('processed_repos', 0)}/{stats['total_repos']} 仓库已处理")

    # 处理每个仓库
    print("[3/5] 开始爬取仓库...")

    all_results = {}  # repo_url -> {tool_name: params}
    repo_urls = list(repos_tools.keys())

    for i, repo_url in enumerate(repo_urls):
        if i % 50 == 0 and i > 0:
            # 每50个仓库汇报一次
            report_progress()

        # 跳过已处理的仓库
        if repo_url in progress.get("repo_results", {}):
            status = progress["repo_results"][repo_url].get("status")
            if status == "success":
                print(f"[SKIP] {repo_url} (already processed)")
                continue

        print(f"\n[{i+1}/{len(repo_urls)}] Processing: {repo_url}")

        tools_found = process_single_repo(repo_url, repos_tools[repo_url])
        all_results[repo_url] = tools_found

        # 立即更新进度
        stats["repo_results"][repo_url] = {
            "status": "success" if tools_found else "no_tools_found",
            "tools_found": len(tools_found)
        }

        # 每10个仓库保存一次进度
        if (i + 1) % 10 == 0:
            save_progress()

    # 最终汇报
    print("\n[4/5] 匹配工具参数...")
    report_progress()

    # 更新工具列表
    print("[5/5] 更新工具参数...")

    updated_tools = []
    matched_count = 0

    for tool in tools_list:
        source = tool.get("source", "")
        tool_name = tool.get("name", "")

        if source in all_results and all_results[source]:
            # 尝试精确匹配
            found = False
            for found_name, found_info in all_results[source].items():
                if normalize_tool_name(found_name) == normalize_tool_name(tool_name):
                    tool["param"] = found_info["params"]
                    matched_count += 1
                    found = True
                    break

            if not found:
                # 模糊匹配
                for found_name, found_info in all_results[source].items():
                    if (normalize_tool_name(found_name) in normalize_tool_name(tool_name) or
                        normalize_tool_name(tool_name) in normalize_tool_name(found_name)):
                        tool["param"] = found_info["params"]
                        matched_count += 1
                        found = True
                        break

        updated_tools.append(tool)

    stats["matched_tools"] = matched_count

    # 保存结果
    print(f"  成功匹配 {matched_count} 个工具参数")
    with open(OUTPUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(updated_tools, f, ensure_ascii=False, indent=2)

    # 同时更新原始文件
    with open(TOOLS_JSON, 'w', encoding='utf-8') as f:
        json.dump(updated_tools, f, ensure_ascii=False, indent=2)

    print(f"\n完成! 结果已保存到 {TOOLS_JSON}")
    report_progress()

if __name__ == "__main__":
    main()
