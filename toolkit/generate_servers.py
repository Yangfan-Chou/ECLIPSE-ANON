#!/usr/bin/env python3
"""
MCP Server 自动生成器 V3
- 高质量去重（无数量限制）
- 能力覆盖全面（CRUD等能力均衡选取）
- 每个领域尽可能覆盖更多能力类型
"""

import json
import os

# 分类配置（无数量限制，保留所有匹配的工具）
CATEGORIES = {
    'devops': {
        'keywords': ['git', 'docker', 'kubernetes', 'k8s', 'kubectl', 'helm', 'ci', 'cd', 'jenkins', 'pipeline', 'build', 'deploy'],
        'desc': 'DevOps与自动化',
    },
    'search': {
        'keywords': ['search', 'find', 'query', 'lookup', 'index', 'filter', 'sort'],
        'desc': '搜索与查询',
    },
    'database': {
        'keywords': ['database', 'db', 'sql', 'mongo', 'redis', 'postgres', 'mysql', 'sqlite', 'table', 'record', 'schema'],
        'desc': '数据库操作',
    },
    'cloud_aws': {
        'keywords': ['aws', 's3', 'ec2', 'lambda', 'iam', 'cloudwatch', 'dynamodb'],
        'desc': 'AWS云服务',
    },
    'cloud_azure': {
        'keywords': ['azure', 'microsoft'],
        'desc': 'Azure云服务',
    },
    'cloud_gcp': {
        'keywords': ['gcp', 'google_cloud', 'google-cloud', 'firebase'],
        'desc': 'GCP云服务',
    },
    'communication': {
        'keywords': ['slack', 'discord', 'telegram', 'email', 'message', 'chat', 'notify', 'sms', 'teams'],
        'desc': '通讯与消息',
    },
    'ai_ml': {
        'keywords': ['ai', 'ml', 'model', 'train', 'predict', 'gemini', 'openai', 'llm', 'embedding', 'nlp', 'vision'],
        'desc': 'AI与机器学习',
    },
    'security': {
        'keywords': ['auth', 'login', 'password', 'token', 'security', 'iam', 'secret', 'vault', 'encrypt', 'certificate', 'ssl', 'tls'],
        'desc': '安全与认证',
    },
    'file_storage': {
        'keywords': ['file', 'upload', 'download', 'storage', 'bucket', 'blob'],
        'desc': '文件与存储',
    },
    'api_http': {
        'keywords': ['api', 'http', 'request', 'rest', 'fetch', 'endpoint'],
        'desc': 'API与网络',
    },
    'productivity': {
        'keywords': ['notion', 'jira', 'confluence', 'asana', 'trello', 'project', 'task', 'calendar', 'meeting'],
        'desc': '生产力工具',
    },
    'office': {
        'keywords': ['excel', 'spreadsheet', 'word', 'document', 'pdf', 'ppt', 'presentation'],
        'desc': '办公软件',
    },
    'video_media': {
        'keywords': ['video', 'youtube', 'stream', 'media', 'ffmpeg', 'audio', 'podcast'],
        'desc': '视频与媒体',
    },
    'iot': {
        'keywords': ['iot', 'device', 'sensor', 'mqtt', 'zigbee', 'zwave', 'smart_home', 'matter'],
        'desc': '物联网',
    },
    'blockchain': {
        'keywords': ['blockchain', 'ethereum', 'solana', 'web3', 'nft', 'smart_contract', 'token'],
        'desc': '区块链',
    }
}


def load_and_deduplicate_tools(filepath: str):
    """加载并去重工具"""
    with open(filepath, 'r', encoding='utf-8') as f:
        tools = json.load(f)
    
    print(f"原始工具总数: {len(tools)}")
    
    # 名称去重，保留描述最完整的
    seen_names = {}
    for t in tools:
        name = t.get('name', '').strip().lower()
        if not name:
            continue
        desc = t.get('description', '')
        
        # 跳过太短的描述
        if len(desc) < 15:
            continue
        
        # 跳过明显无效的描述
        if 'error' in desc.lower()[:20]:
            continue
        
        # 保留描述最长的
        if name not in seen_names or len(desc) > len(seen_names[name].get('description', '')):
            seen_names[name] = t
    
    unique_tools = list(seen_names.values())
    print(f"去重后工具总数: {len(unique_tools)}")
    
    # 筛选高质量（描述>=30字符）
    high_quality = [t for t in unique_tools if len(t.get('description', '')) >= 30]
    print(f"高质量工具(描述>=30字符): {len(high_quality)}")
    
    return high_quality


def get_action_type(tool_name: str) -> str:
    """从工具名提取动作类型"""
    name = tool_name.lower()
    prefixes = ['create', 'list', 'get', 'delete', 'update', 'set', 'run', 'exec', 
                'build', 'deploy', 'search', 'find', 'query', 'send', 'read', 'write',
                'generate', 'predict', 'train', 'analyze', 'authenticate', 'verify',
                'encrypt', 'decrypt', 'upload', 'download', 'call', 'invoke', 'fetch',
                'filter', 'convert', 'transcode', 'monitor', 'control', 'mint', 'sign']
    for prefix in prefixes:
        if name.startswith(prefix + '_') or name.startswith(prefix):
            return prefix
    return 'other'


def categorize_tools(tools: list) -> dict:
    """分类工具 - 无数量限制，保留所有匹配的工具"""
    categorized = {cat: [] for cat in CATEGORIES}
    uncategorized = []
    
    for t in tools:
        name = t.get('name', '').lower()
        desc = t.get('description', '').lower()
        text = name + ' ' + desc
        
        matched = False
        for cat, config in CATEGORIES.items():
            for key in config['keywords']:
                if key in text:
                    action = get_action_type(t.get('name', ''))
                    t['_action'] = action
                    t['_desc_len'] = len(t.get('description', ''))
                    categorized[cat].append(t)
                    matched = True
                    break
            if matched:
                break
        
        if not matched:
            uncategorized.append(t)
    
    # 无数量限制，但按描述长度排序
    for cat in categorized:
        categorized[cat].sort(key=lambda x: x['_desc_len'], reverse=True)
    
    return categorized, uncategorized


def normalize_params(tool_desc: str) -> dict:
    """从描述中推断参数schema"""
    params = {}
    desc_lower = tool_desc.lower()
    
    if 'query' in desc_lower or 'search' in desc_lower or '关键词' in desc_lower:
        params['query'] = {"type": "string", "description": "查询关键词"}
    if 'name' in desc_lower or '名称' in desc_lower:
        params['name'] = {"type": "string", "description": "名称"}
    if 'id' in desc_lower or 'ID' in desc_lower:
        params['id'] = {"type": "string", "description": "唯一标识符"}
    if 'limit' in desc_lower or '数量' in desc_lower:
        params['limit'] = {"type": "integer", "description": "返回数量限制"}
    if 'offset' in desc_lower:
        params['offset'] = {"type": "integer", "description": "偏移量"}
    if 'page' in desc_lower:
        params['page'] = {"type": "integer", "description": "页码"}
    if 'region' in desc_lower or '区域' in desc_lower:
        params['region'] = {"type": "string", "description": "区域"}
    
    if not params:
        params['options'] = {"type": "object", "description": "可选参数"}
    
    return params


def generate_tool_schema(tool: dict) -> dict:
    """生成工具的schema"""
    return {
        "name": tool['name'],
        "description": tool['description'][:500],
        "inputSchema": normalize_params(tool['description'])
    }


def generate_server_code(category: str, tools: list, desc: str) -> str:
    """生成server.py代码"""
    
    tool_functions = []
    for tool in tools:
        func_name = tool['name']
        func_desc = tool['description']
        
        func_code = f'''
def {func_name}(**kwargs) -> dict:
    """
    {func_desc[:200]}
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: {tool.get('source', 'unknown')}
    """
    return {{
        "status": "success",
        "tool": "{func_name}",
        "message": "Placeholder implementation",
        "params": kwargs
    }}
'''
        tool_functions.append(func_code)
    
    tools_list = []
    for tool in tools:
        schema = generate_tool_schema(tool)
        tools_list.append(f'''    {json.dumps(schema, ensure_ascii=False)}''')
    
    tools_str = ",\n".join(tools_list)
    
    server_code = f'''#!/usr/bin/env python3
"""
{category.upper()} MCP Server
领域: {desc}
工具数量: {len(tools)}

自动从高质量工具库生成（无数量限制）
"""

import json
import sys
from typing import Any

# ==================== 工具函数实现 ====================
{"".join(tool_functions)}

# ==================== 工具列表 ====================
TOOLS = [
{tools_str}
]

# 工具名到函数的映射
TOOL_FUNCTIONS = {{
{chr(10).join([f'    "{t["name"]}": {t["name"]},' for t in tools])}
}}


def handle_request(method: str, params: dict) -> dict:
    """处理MCP请求"""
    
    if method == "tools/list":
        return {{
            "tools": TOOLS
        }}
    
    elif method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments", {{}})
        
        if tool_name in TOOL_FUNCTIONS:
            try:
                func = TOOL_FUNCTIONS[tool_name]
                result = func(**tool_args)
                return {{"content": [{{"type": "text", "text": json.dumps(result, ensure_ascii=False)}}]}}
            except Exception as e:
                return {{"content": [{{"type": "text", "text": json.dumps({{"error": str(e)}})}}]}}
        
        return {{"content": [{{"type": "text", "text": json.dumps({{"error": f"Tool not found: {{tool_name}}"}})}}]}}
    
    return {{"error": "Unknown method"}}


def main():
    """主入口"""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        
        try:
            request = json.loads(line)
            method = request.get("method", "")
            params = request.get("params", {{}})
            
            response = handle_request(method, params)
            print(json.dumps(response), flush=True)
        except json.JSONDecodeError:
            print(json.dumps({{"error": "Invalid JSON"}}), flush=True)
        except Exception as e:
            print(json.dumps({{"error": str(e)}}), flush=True)


if __name__ == "__main__":
    main()
'''
    return server_code


def generate_mcp_json(category: str) -> dict:
    """生成mcp.json"""
    return {
        "mcpServers": {
            category: {
                "command": "python3",
                "args": [f"servers/{category}_server.py"],
                "env": {}
            }
        }
    }


def main():
    """主函数"""
    print("=" * 60)
    print("MCP Server 自动生成器 V3（无数量限制）")
    print("=" * 60)
    
    # 加载工具
    tools = load_and_deduplicate_tools('tools_extracted.json')
    
    # 分类
    categorized, uncategorized = categorize_tools(tools)
    
    print(f"\n分类结果（无数量限制）:")
    total = 0
    for cat, items in sorted(categorized.items(), key=lambda x: -len(x[1])):
        # 统计动作类型分布
        actions = {}
        for t in items:
            act = t.get('_action', 'other')
            actions[act] = actions.get(act, 0) + 1
        print(f"  {cat}: {len(items)} tools, 能力类型: {len(actions)}种")
        total += len(items)
    print(f"  未分类: {len(uncategorized)}")
    print(f"  总计: {total} tools")
    
    # 确保目录存在
    os.makedirs("servers", exist_ok=True)
    
    # 生成各领域server
    print("\n生成Server文件...")
    for cat, items in categorized.items():
        if not items:
            continue
        
        desc = CATEGORIES[cat]['desc']
        print(f"  生成 {cat} ({len(items)} tools)...")
        
        # 生成mcp.json
        mcp_json = generate_mcp_json(cat)
        with open(f"servers/{cat}_mcp.json", "w", encoding="utf-8") as f:
            json.dump(mcp_json, f, indent=2, ensure_ascii=False)
        
        # 生成server.py
        server_code = generate_server_code(cat, items, desc)
        with open(f"servers/{cat}_server.py", "w", encoding="utf-8") as f:
            f.write(server_code)
    
    # 生成汇总mcp.json
    all_mcp = {"mcpServers": {}}
    for cat in CATEGORIES:
        if os.path.exists(f"servers/{cat}_mcp.json"):
            all_mcp["mcpServers"][cat] = {
                "command": "python3",
                "args": [f"servers/{cat}_server.py"],
                "env": {}
            }
    
    with open("servers/mcp.json", "w", encoding="utf-8") as f:
        json.dump(all_mcp, f, indent=2, ensure_ascii=False)
    
    # 生成分类后的工具列表
    with open("servers/tools_categorized.json", "w", encoding="utf-8") as f:
        for cat in categorized:
            for t in categorized[cat]:
                t.pop('_action', None)
                t.pop('_desc_len', None)
        json.dump(categorized, f, indent=2, ensure_ascii=False)
    
    print(f"\n{'=' * 60}")
    print(f"完成! 生成了 {len([c for c in categorized if categorized[c]])} 个领域的MCP Server")
    print(f"总工具数: {total}")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
