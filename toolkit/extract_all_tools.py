#!/usr/bin/env python3
"""
MCP Server Tool Extractor - 完备版
遍历所有仓库的所有文件来提取工具信息
"""

import os
import re
import json
import time
import requests
from pathlib import Path
from typing import Dict, List, Optional, Set
from urllib.parse import urlparse
from collections import defaultdict
import base64

# 自动加载.env配置
_env_file = os.path.join(os.path.dirname(__file__), '.env')
if os.path.exists(_env_file):
    with open(_env_file) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                os.environ[key] = value

# 配置
GITHUB_TOKEN = os.environ.get('GITHUB_TOKEN', '')
DEEPSEEK_API_KEY = os.environ.get('DEEPSEEK_API_KEY', '')
DEEPSEEK_BASE_URL = os.environ.get('DEEPSEEK_BASE_URL', 'https://api.deepseek.com')

HEADERS = {
    'Accept': 'application/vnd.github.v3+json',
    'User-Agent': 'MCP-Tool-Extractor-Full'
}
if GITHUB_TOKEN:
    HEADERS['Authorization'] = f'token {GITHUB_TOKEN}'

# 允许的文件扩展名
CODE_EXTS = {'.py', '.ts', '.js', '.jsx', '.tsx', '.go', '.rs', '.java', '.cs', '.rb', '.php'}
CONFIG_FILES = {'package.json', 'pyproject.toml', 'setup.py', 'setup.cfg', 'Cargo.toml', 'composer.json'}
DOC_FILES = {'README.md', 'README.zh.md', 'README.ja.md', 'README.ko.md', 'README.mdx', 'README.txt'}


def github_request(url: str, max_retries: int = 3) -> Optional[Dict]:
    """GitHub API请求"""
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=30)
            if resp.status_code == 200:
                return resp.json()
            elif resp.status_code == 403:
                reset_time = int(resp.headers.get('X-RateLimit-Reset', 0))
                wait_time = max(reset_time - time.time(), 0) + 5
                print(f"Rate limited, waiting {wait_time:.0f}s...")
                time.sleep(min(wait_time, 180))
            return None
        except Exception as e:
            time.sleep(2)
    return None


def get_file_content(url: str) -> Optional[str]:
    """获取文件内容"""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        if resp.status_code == 200:
            data = resp.json()
            # 处理base64编码的内容
            if 'content' in data:
                content = data['content']
                encoding = data.get('encoding', 'base64')
                if encoding == 'base64':
                    return base64.b64decode(content).decode('utf-8')
            # 处理下载URL
            elif 'download_url' in data and data['download_url']:
                dl_resp = requests.get(data['download_url'], timeout=20)
                if dl_resp.status_code == 200:
                    return dl_resp.text
    except:
        pass
    return None


def get_all_files_from_tree(owner: str, repo: str, branch: str = None) -> List[Dict]:
    """使用Git Tree API获取所有文件"""
    files = []
    
    # 获取仓库信息获取默认分支
    repo_url = f"https://api.github.com/repos/{owner}/{repo}"
    repo_info = github_request(repo_url)
    if not repo_info:
        return files
    
    default_branch = branch or repo_info.get('default_branch', 'main')
    
    # 获取完整树结构
    tree_url = f"https://api.github.com/repos/{owner}/{repo}/git/trees/{default_branch}?recursive=1"
    tree = github_request(tree_url)
    if not tree:
        return files
    
    for item in tree.get('tree', []):
        if item.get('type') == 'blob':
            path = item.get('path', '')
            # 跳过隐藏目录和大型二进制文件
            if any(x in path for x in ['.git/', 'node_modules/', '__pycache__/', '.venv/', 'vendor/', 'dist/', 'build/']):
                continue
            # 只保留代码和配置文件
            ext = Path(path).suffix.lower()
            filename = path.split('/')[-1]
            if ext in CODE_EXTS or filename in CONFIG_FILES or filename in DOC_FILES:
                files.append({
                    'path': path,
                    'name': filename,
                    'sha': item.get('sha', '')
                })
    
    return files


def extract_from_file(content: str, filename: str, repo_url: str) -> List[Dict]:
    """从文件内容提取工具"""
    tools = []
    ext = Path(filename).suffix.lower()
    
    # package.json
    if filename == 'package.json':
        try:
            pkg = json.loads(content)
            name = pkg.get('name', '')
            desc = pkg.get('description', '')
            
            # 主要工具
            if name and 'mcp' in (name + desc).lower():
                tools.append({
                    'name': name,
                    'description': desc[:500] if desc else f"MCP server: {name}",
                    'source': repo_url,
                    'file': filename,
                    'parameters': []
                })
            
            # bin命令
            for cmd, path in pkg.get('bin', {}).items():
                tools.append({
                    'name': cmd,
                    'description': f"CLI command from {path}",
                    'source': repo_url,
                    'file': filename,
                    'parameters': []
                })
            
            # scripts
            for script in pkg.get('scripts', {}).keys():
                if script not in ['install', 'test', 'build', 'start', 'dev']:
                    tools.append({
                        'name': script,
                        'description': f"npm script: {script}",
                        'source': repo_url,
                        'file': filename,
                        'parameters': []
                    })
                    
        except:
            pass
    
    # Python文件
    elif ext == '.py':
        # 装饰器模式
        patterns = [
            r'@.*?\.tool\s*\(\s*["\']([^"\']+)["\']',
            r'@server\.tool\s*\(\s*["\']([^"\']+)["\']',
            r'@mcp\.tool\s*\(\s*["\']([^"\']+)["\']',
            r'@fastmcp\.tool\s*\(\s*["\']([^"\']+)["\']',
            r'@modelcontextprotocol\.tool\s*\(\s*["\']([^"\']+)["\']',
        ]
        
        for pattern in patterns:
            for match in re.finditer(pattern, content):
                tool_name = match.group(1)
                # 尝试获取描述
                desc = extract_description_from_context(content, match.start())
                tools.append({
                    'name': tool_name,
                    'description': desc if desc else f"Python tool: {tool_name}",
                    'source': repo_url,
                    'file': filename,
                    'parameters': []
                })
        
        for match in re.finditer(r'def\s+(\w+(?:_tool|_func|_handler|_command))\s*\(', content):
            tool_name = match.group(1)
            desc = extract_description_from_context(content, match.start())
            tools.append({
                'name': tool_name,
                'description': desc if desc else f"Python function: {tool_name}",
                'source': repo_url,
                'file': filename,
                'parameters': []
            })

        # 类定义模式
        for match in re.finditer(r'class\s+(\w+(?:Tool|Server|MCP))\s*[:\(]', content):
            tool_name = match.group(1)
            tools.append({
                'name': tool_name,
                'description': f"Python class: {tool_name}",
                'source': repo_url,
                'file': filename,
                'parameters': []
            })
    
    # TypeScript/JavaScript文件
    elif ext in {'.ts', '.js', '.tsx', '.jsx'}:
        # 工具定义模式
        patterns = [
            r'name\s*:\s*["\']([^"\']+)["\']',
            r'tool\s*\(\s*{[^}]*name\s*:\s*["\']([^"\']+)["\']',
            r'export\s+const\s+(\w+Tool)\s*=',
            r'export\s+function\s+(\w+Tool)\s*\(',
            r'export\s+class\s+(\w+Tool)\s*',
            r'"(\w+)"\s*:\s*{[^}]*description',
        ]
        
        for pattern in patterns:
            for match in re.finditer(pattern, content):
                tool_name = match.group(1)
                if len(tool_name) > 2:
                    desc = extract_description_from_context(content, match.start())
                    tools.append({
                        'name': tool_name,
                        'description': desc if desc else f"Tool: {tool_name}",
                        'source': repo_url,
                        'file': filename,
                        'parameters': []
                    })
    
    # README文件
    if 'readme' in filename.lower():
        readme_tools = extract_from_readme(content, repo_url)
        tools.extend(readme_tools)
    
    # pyproject.toml
    elif filename == 'pyproject.toml':
        name_match = re.search(r'name\s*=\s*["\']([^"\']+)["\']', content)
        desc_match = re.search(r'description\s*=\s*["\']([^"\']+)["\']', content)
        if name_match:
            tools.append({
                'name': name_match.group(1),
                'description': desc_match.group(1) if desc_match else "Python project",
                'source': repo_url,
                'file': filename,
                'parameters': []
            })
    
    return tools


def extract_description_from_context(content: str, pos: int, window: int = 500) -> str:
    """从上下文提取描述"""
    context = content[max(0, pos-window):pos+window]
    
    # 查找description
    patterns = [
        r'description\s*=\s*["\']([^"\']+)["\']',
        r'["\']description["\']\s*:\s*["\']([^"\']+)["\']',
        r':\s*["\']([^"\']+)["\']\s*(?:,|})',  # "key": "value"
    ]
    
    for pattern in patterns:
        match = re.search(pattern, context)
        if match:
            return match.group(1)[:200]
    
    # 查找docstring
    # Python docstring
    doc_match = re.search(r'"""(.+?)"""', context)
    if doc_match:
        return doc_match.group(1).strip()[:200]
    
    # 查找注释
    comment_match = re.search(r'#\s*(.+)$', context.split('\n')[0])
    if comment_match:
        return comment_match.group(1).strip()[:200]
    
    return ""


def extract_from_readme(content: str, repo_url: str) -> List[Dict]:
    """从README提取工具列表"""
    tools = []
    lines = content.split('\n')
    
    # 找到工具部分
    tool_headers = [
        '## Tools', '## Available Tools', '## Functions', '## API',
        '## Methods', '### Tools', '## MCP Tools', '## Server Tools',
        '## Commands', '## Features', '## Tools Available'
    ]
    
    in_tools = False
    for i, line in enumerate(lines):
        # 检查是否是工具部分开始
        for header in tool_headers:
            if header in line:
                in_tools = True
                break
        
        if not in_tools:
            continue
            
        # 检查是否离开工具部分
        if line.startswith('## ') and not any(h in line for h in tool_headers):
            in_tools = False
            continue
        
        # 解析工具行
        # 格式1: - [name](url) - description
        match = re.match(r'[-\*]\s+\[([^\]]+)\]\([^)]+\)\s*[-–—:]\s*(.+)', line)
        if match:
            name, desc = match.groups()
            name = name.strip()
            desc = desc.strip()
            if name and desc and len(name) > 1:
                tools.append({
                    'name': name,
                    'description': desc[:300],
                    'source': repo_url,
                    'file': 'README',
                    'parameters': []
                })
            continue

        # 格式2: - `name` - description
        match = re.match(r'[-\*]\s+`([^`]+)`\s*[-–—:]\s*(.+)', line)
        if match:
            name, desc = match.groups()
            name = name.strip()
            desc = desc.strip()
            if name and desc and len(name) > 1:
                tools.append({
                    'name': name,
                    'description': desc[:300],
                    'source': repo_url,
                    'file': 'README',
                    'parameters': []
                })
            continue

        # 格式3: - name: description
        match = re.match(r'[-\*]\s+(\w+)\s*[-–—:]\s*(.+)', line)
        if match:
            name, desc = match.groups()
            name = name.strip()
            desc = desc.strip()
            if name and desc and len(name) > 2 and not name.startswith('http'):
                tools.append({
                    'name': name,
                    'description': desc[:300],
                    'source': repo_url,
                    'file': 'README',
                    'parameters': []
                })
    
    return tools


def get_deepseek_balance() -> str:
    """查询 DeepSeek API 余额"""
    if not DEEPSEEK_API_KEY:
        return "未配置"
    try:
        resp = requests.get(
            f"{DEEPSEEK_BASE_URL}/v1/balance",
            headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}"},
            timeout=15
        )
        if resp.status_code == 200:
            data = resp.json()
            if data.get('is_available') == False:
                return "余额不足"
            balances = data.get('balance_infos', [])
            if balances:
                return f"${balances[0].get('total_balance', '?')} USD"
            return f"${data.get('total_balance', '?')}"
        else:
            return f"查询失败({resp.status_code})"
    except Exception as e:
        return f"查询异常({str(e)[:30]})"


def extract_with_deepseek(repo_url: str, files_data: List[Dict]) -> List[Dict]:
    """使用DeepSeek API智能提取工具（含参数）"""
    if not DEEPSEEK_API_KEY:
        print("    警告: 未配置DeepSeek API Key")
        return []

    tools = []

    if not files_data:
        return []

    prompt = f"""你是一个MCP工具提取专家。请从以下GitHub仓库的文件内容中提取所有MCP工具/函数，并给出每个工具的完整参数定义。

仓库URL: {repo_url}

请分析每个文件，找出所有MCP工具。返回JSON数组格式：
[{{"name": "工具名", "description": "工具描述（完整描述功能）", "parameters": [{{"name": "参数名", "type": "参数类型如string/integer/boolean/object等", "description": "参数说明", "required": true或false}}]}}]

注意：
1. 工具名通常是函数名或工具定义名
2. 描述要完整，能清楚说明工具功能
3. parameters数组列出该工具的所有输入参数，包含name、type、description、required字段
4. 如果某个工具没有参数，parameters为空数组[]
5. 只返回JSON数组，不要其他内容"""

    for f in files_data:
        content = f.get('content', '')
        if content and len(content) > 8000:
            content = content[:8000] + '...'
        if content:
            prompt += f"\n\n--- 文件: {f['path']} ---\n{content}"
    
    try:
        resp = requests.post(
            f"{DEEPSEEK_BASE_URL}/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": "deepseek-chat",
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 4000
            },
            timeout=90
        )
        
        if resp.status_code == 200:
            result = resp.json()
            content = result['choices'][0]['message']['content']
            # 解析JSON
            json_match = re.search(r'\[.*\]', content, re.DOTALL)
            if json_match:
                try:
                    tools_data = json.loads(json_match.group())
                    for t in tools_data:
                        if 'name' in t and t['name']:
                            tools.append({
                                'name': t['name'],
                                'description': t.get('description', '')[:300],
                                'source': repo_url,
                                'file': 'AI提取',
                                'parameters': t.get('parameters', [])
                            })
                except json.JSONDecodeError as e:
                    print(f"    JSON解析错误: {e}")
        else:
            print(f"    API错误: {resp.status_code}")
    except Exception as e:
        print(f"    DeepSeek error: {e}")
    
    return tools


def process_repo(repo_url: str) -> List[Dict]:
    """处理单个仓库 - 使用DeepSeek AI提取"""
    print(f"    正在处理: {repo_url}")
    
    # 解析仓库URL
    parsed = urlparse(repo_url)
    path_parts = parsed.path.strip('/').split('/')
    if len(path_parts) < 2:
        return []
    
    owner, repo = path_parts[0], path_parts[1].replace('.git', '')
    
    # 获取所有文件
    files = get_all_files_from_tree(owner, repo)
    
    if not files:
        print(f"    无法获取文件列表")
        return []
    
    print(f"    获取到 {len(files)} 个文件")
    
    # 下载所有文件内容
    files_data = []
    for f in files:
        file_url = f"https://api.github.com/repos/{owner}/{repo}/contents/{f['path']}"
        content = get_file_content(file_url)
        if content:
            files_data.append({
                'path': f['path'],
                'content': content
            })
    
    print(f"    下载了 {len(files_data)} 个文件内容")
    
    # 使用DeepSeek提取
    tools = extract_with_deepseek(repo_url, files_data)
    print(f"    DeepSeek提取到 {len(tools)} 个工具")
    
    return tools


def main():
    """主函数"""
    print("=" * 70)
    print("MCP Tool Extractor - AI智能提取版(含参数)")
    print("=" * 70)

    # 读取仓库列表
    with open('github_repos.txt', 'r') as f:
        repos = [l.strip() for l in f if l.strip()]

    print(f"Total repositories: {len(repos)}")
    print(f"GitHub Token: {'Configured' if GITHUB_TOKEN else 'NOT SET'}")
    print(f"DeepSeek API: {'Configured' if DEEPSEEK_API_KEY else 'NOT SET'}")
    if DEEPSEEK_API_KEY:
        print(f"DeepSeek Balance: {get_deepseek_balance()}")
    print()

    all_tools = []
    error_count = 0
    done_count = 0
    last_report_time = time.time()
    report_interval = 60  # 初始汇报间隔(秒)
    last_balance_check = time.time()
    balance_check_interval = 120  # 余额查询间隔(秒)

    for i, repo in enumerate(repos):
        try:
            tools = process_repo(repo)

            if tools:
                all_tools.extend(tools)
                print(f"[{i+1}/{len(repos)}] {repo}: {len(tools)} tools")
            else:
                print(f"[{i+1}/{len(repos)}] {repo}: 0 tools")

            done_count += 1

        except Exception as e:
            error_count += 1
            print(f"[{i+1}/{len(repos)}] {repo}: ERROR - {str(e)[:50]}")

        # 每10个仓库保存进度
        if (i + 1) % 10 == 0:
            with open('tools_extracted.json', 'w', encoding='utf-8') as f:
                json.dump(all_tools, f, indent=2, ensure_ascii=False)

        # 动态汇报进度
        now = time.time()
        elapsed = now - last_report_time
        if elapsed >= report_interval:
            progress_pct = (i + 1) / len(repos) * 100
            eta_min = elapsed / (i + 1) * (len(repos) - i - 1) / 60 if i > 0 else 0
            balance_info = ""
            if DEEPSEEK_API_KEY and (now - last_balance_check) >= balance_check_interval:
                balance_info = f" | DeepSeek余额: {get_deepseek_balance()}"
                last_balance_check = now
            print(f"\n>>> 进度汇报 [{i+1}/{len(repos)}] ({progress_pct:.1f}%) | "
                  f"已提取 {len(all_tools)} tools | "
                  f"错误 {error_count} | "
                  f"预计剩余 {eta_min:.1f}min{balance_info} <<<\n")
            last_report_time = now
            # 根据进度动态调整汇报间隔：开始时频繁，进度过半后放慢
            if progress_pct < 30:
                report_interval = 30
            elif progress_pct < 60:
                report_interval = 60
            else:
                report_interval = 120

        # 避免请求过快
        time.sleep(1)

    # 保存最终结果
    with open('tools_extracted.json', 'w', encoding='utf-8') as f:
        json.dump(all_tools, f, indent=2, ensure_ascii=False)

    final_balance = get_deepseek_balance() if DEEPSEEK_API_KEY else "N/A"
    print(f"\n{'=' * 70}")
    print(f"Done! Total: {len(all_tools)} tools, {error_count} errors")
    print(f"Final DeepSeek Balance: {final_balance}")
    print(f"Results saved to tools_extracted.json")
    print(f"{'=' * 70}")


if __name__ == '__main__':
    main()
