#!/usr/bin/env python3
"""
MCP Host - 统一调度多个MCP Server
修复版本 - 修复工具名称中的特殊字符问题
"""

import json
import os
import sys
import subprocess
import asyncio
import requests
import re
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field
from datetime import datetime

# 加载环境变量
_env_file = os.path.join(os.path.dirname(__file__), '.env')
if os.path.exists(_env_file):
    with open(_env_file) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                os.environ.setdefault(key, value)

DEEPSEEK_API_KEY = os.environ.get('DEEPSEEK_API_KEY', '')
DEEPSEEK_BASE_URL = os.environ.get('DEEPSEEK_BASE_URL', 'https://api.deepseek.com')
DEEPSEEK_MODEL = "deepseek-chat"


def sanitize_tool_name(name: str) -> str:
    """清理工具名称，只保留字母数字下划线和连字符"""
    # 替换特殊字符为下划线
    sanitized = re.sub(r'[^a-zA-Z0-9_-]', '_', name)
    # 避免连续下划线
    sanitized = re.sub(r'_+', '_', sanitized)
    # 避免以下划线开头或结尾
    sanitized = sanitized.strip('_')
    # 如果为空，给一个默认值
    if not sanitized:
        sanitized = 'tool'
    return sanitized


@dataclass
class MCPTool:
    """MCP工具定义"""
    name: str
    description: str
    input_schema: Dict[str, Any]
    server: str
    original_name: str = ""  # 保存原始名称


@dataclass
class MCPServer:
    """MCP Server连接"""
    name: str
    process: Optional[subprocess.Popen] = None
    tools: List[MCPTool] = field(default_factory=list)
    capabilities: Dict = field(default_factory=dict)


@dataclass
class ToolCall:
    """工具调用记录"""
    tool_name: str
    arguments: Dict[str, Any]
    result: Any = None
    server: str = ""
    timestamp: str = ""


class MCPHost:
    """MCP Host - 统一调度多个MCP Server"""
    
    def __init__(self):
        self.servers: Dict[str, MCPServer] = {}
        self.all_tools: List[MCPTool] = []
        self.conversation_history: List[Dict] = []
        self.tool_calls_history: List[ToolCall] = []
        self.capability_boundaries: Dict = {}
        self.tool_name_map: Dict[str, str] = {}  # 映射sanitized名称到原始名称
        
    def load_capability_boundaries(self):
        """加载能力边界定义"""
        cb_file = os.path.join(os.path.dirname(__file__), 'capability_boundaries.json')
        if os.path.exists(cb_file):
            with open(cb_file, 'r', encoding='utf-8') as f:
                self.capability_boundaries = json.load(f)
            print(f"加载了 {len(self.capability_boundaries)} 个领域的能力边界")
    
    def load_tools_from_categorized(self):
        """从分类文件中加载所有工具"""
        tools_file = os.path.join(os.path.dirname(__file__), 'servers', 'tools_categorized.json')
        if not os.path.exists(tools_file):
            print(f"警告: 工具文件不存在 {tools_file}")
            return
            
        with open(tools_file, 'r', encoding='utf-8') as f:
            categorized_tools = json.load(f)
        
        for server_name, tools in categorized_tools.items():
            for t in tools:
                original_name = t.get('name', '')
                sanitized_name = sanitize_tool_name(original_name)
                
                self.tool_name_map[sanitized_name] = original_name
                
                tool = MCPTool(
                    name=sanitized_name,
                    original_name=original_name,
                    description=t.get('description', ''),
                    input_schema={"type": "object", "properties": {}},
                    server=server_name
                )
                self.all_tools.append(tool)
        
        print(f"加载了 {len(self.all_tools)} 个工具")
        print(f"已清理 {len(self.tool_name_map)} 个工具名称")
    
    def load_server_config(self, mcp_json_path: str):
        """加载server配置"""
        with open(mcp_json_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
        
        servers = config.get('mcpServers', {})
        print(f"加载了 {len(servers)} 个MCP Server配置")
        return servers
    
    def get_tools_for_function_calling(self, max_tools: int = 100) -> List[Dict]:
        """获取适合DeepSeek function calling格式的工具定义（限制数量）"""
        tools = []
        
        # 按server分组，确保覆盖所有领域
        by_server = {}
        for tool in self.all_tools:
            if tool.server not in by_server:
                by_server[tool.server] = []
            by_server[tool.server].append(tool)
        
        # 每个领域取前N个工具
        tools_per_server = max(10, max_tools // len(by_server) if by_server else 1)
        
        for server_name, server_tools in by_server.items():
            for tool in server_tools[:tools_per_server]:
                desc = tool.description[:200] if len(tool.description) > 200 else tool.description
                
                tools.append({
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": f"[{tool.server}] {desc}",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "param": {
                                    "type": "string",
                                    "description": "工具参数"
                                }
                            },
                            "required": []
                        }
                    }
                })
        
        return tools
    
    def get_tools_description(self, max_tools: int = 100) -> str:
        """获取所有工具的描述（精简版）"""
        desc = "你拥有以下MCP工具可以使用：\n\n"
        
        # 按server分组
        by_server = {}
        for tool in self.all_tools:
            if tool.server not in by_server:
                by_server[tool.server] = []
            by_server[tool.server].append(tool)
        
        count = 0
        for server_name, tools in by_server.items():
            if count >= max_tools:
                break
            desc += f"## {server_name} 领域\n"
            for tool in tools[:10]:
                if count >= max_tools:
                    break
                short_desc = tool.description[:80] + "..." if len(tool.description) > 80 else tool.description
                desc += f"- `{tool.name}`: {short_desc}\n"
                count += 1
            desc += "\n"
        
        return desc
    
    def call_deepseek(self, messages: List[Dict], tools: List[Dict] = None) -> Dict:
        """调用DeepSeek API"""
        if not DEEPSEEK_API_KEY:
            return {"error": "DeepSeek API Key未设置"}
        
        headers = {
            "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
            "Content-Type": "application/json"
        }
        
        data = {
            "model": DEEPSEEK_MODEL,
            "messages": messages,
            "temperature": 0.7,
            "max_tokens": 4000
        }
        
        # 添加工具定义
        if tools:
            data["tools"] = tools
        
        try:
            response = requests.post(
                f"{DEEPSEEK_BASE_URL}/v1/chat/completions",
                headers=headers,
                json=data,
                timeout=120
            )
            result = response.json()
            return result
        except Exception as e:
            return {"error": str(e)}
    
    def parse_tool_calls(self, response: Dict) -> List[Dict]:
        """解析工具调用"""
        if 'choices' not in response:
            return []
        
        choices = response.get('choices', [])
        if not choices:
            return []
        
        message = choices[0].get('message', {})
        
        # 检查是否有工具调用
        if 'tool_calls' in message:
            return message['tool_calls']
        
        return []
    
    def execute_tool(self, tool_call: Dict) -> Dict:
        """执行工具调用"""
        try:
            func_name = tool_call.get('function', {}).get('name', '')
            args_str = tool_call.get('function', {}).get('arguments', '{}')
            
            # 尝试解析参数
            try:
                args = json.loads(args_str)
            except:
                args = {"param": args_str}
            
            # 查找工具定义（使用sanitized名称）
            tool_def = None
            original_name = self.tool_name_map.get(func_name, func_name)
            
            for t in self.all_tools:
                if t.name == func_name or t.original_name == original_name:
                    tool_def = t
                    break
            
            if not tool_def:
                return {"error": f"工具 {func_name} 不存在"}
            
            # 占位符实现 - 返回模拟结果
            result = {
                "status": "success",
                "tool": func_name,
                "server": tool_def.server,
                "message": f"这是 {func_name} 的占位符实现",
                "description": tool_def.description[:200],
                "params": args,
                "note": "模拟执行"
            }
            
            # 记录工具调用
            self.tool_calls_history.append(ToolCall(
                tool_name=func_name,
                arguments=args,
                result=result,
                server=tool_def.server,
                timestamp=datetime.now().isoformat()
            ))
            
            return result
            
        except Exception as e:
            return {"error": f"执行失败: {str(e)}"}
    
    async def chat(self, user_message: str, max_turns: int = 10) -> Dict:
        """与用户进行多轮对话"""
        result = {
            "success": False,
            "message": "",
            "tool_calls": [],
            "final_answer": "",
            "tasks_completed": []
        }
        
        # 初始化对话
        self.conversation_history = []
        
        # 系统提示 - 简化版
        system_prompt = """你是一个AI助手，需要通过调用工具来回答用户问题。
请使用function call格式来调用工具。"""
        
        self.conversation_history.append({"role": "system", "content": system_prompt})
        self.conversation_history.append({"role": "user", "content": user_message})
        
        # 获取工具定义
        tools_def = self.get_tools_for_function_calling(max_tools=128)
        print(f"使用 {len(tools_def)} 个工具定义进行调用")
        
        for turn in range(max_turns):
            # 调用LLM
            response = self.call_deepseek(self.conversation_history, tools_def)
            
            if 'error' in response:
                result["message"] = f"API错误: {response['error']}"
                return result
            
            # 检查是否返回了有效响应
            if 'choices' not in response or not response['choices']:
                result["message"] = f"API返回无效响应: {response}"
                return result
            
            # 获取回复
            choices = response.get('choices', [])
            assistant_msg = choices[0].get('message', {})
            content = assistant_msg.get('content', '')
            
            # 添加助手回复到历史
            self.conversation_history.append(assistant_msg)
            
            # 检查是否有工具调用
            tool_calls = self.parse_tool_calls(response)
            
            if not tool_calls:
                # 没有工具调用，任务完成
                result["success"] = True
                result["final_answer"] = content if content else "任务已处理"
                result["message"] = "任务完成"
                break
            
            # 执行工具调用
            turn_tool_calls = []
            for tc in tool_calls:
                result_execution = self.execute_tool(tc)
                tool_name = tc.get('function', {}).get('name', '')
                
                turn_tool_calls.append({
                    "tool": tool_name,
                    "result": result_execution
                })
                
                # 将结果添加到对话历史
                tool_result_msg = {
                    "role": "tool",
                    "content": json.dumps(result_execution, ensure_ascii=False)
                }
                self.conversation_history.append(tool_result_msg)
            
            result["tool_calls"].extend(turn_tool_calls)
            
            # 显示进度
            print(f"\n[轮次 {turn+1}] 执行了 {len(tool_calls)} 个工具")
            for tc in turn_tool_calls:
                status = tc['result'].get('status', 'unknown')
                print(f"  - {tc['tool']}: {status}")
        
        if not result["success"]:
            result["message"] = "达到最大轮次限制"
        
        return result
    
    def reset(self):
        """重置对话历史"""
        self.conversation_history = []
        self.tool_calls_history = []


async def main():
    """主函数"""
    print("=" * 60)
    print("MCP Host - 统一调度多个MCP Server")
    print("=" * 60)
    
    host = MCPHost()
    
    # 加载能力边界
    host.load_capability_boundaries()
    
    # 加载工具
    host.load_tools_from_categorized()
    
    # 加载server配置
    mcp_config_path = os.path.join(os.path.dirname(__file__), 'servers', 'mcp.json')
    if os.path.exists(mcp_config_path):
        servers = host.load_server_config(mcp_config_path)
        
        print(f"\n总计: {len(host.all_tools)} 个工具, {len(servers)} 个服务器")
        
        # 测试对话
        print("\n" + "=" * 60)
        print("测试对话")
        print("=" * 60)
        
        test_questions = [
            "搜索Kubernetes教程",
        ]
        
        for q in test_questions:
            print(f"\n用户: {q}")
            print("-" * 40)
            result = await host.chat(q, max_turns=3)
            print(f"助手: {result.get('final_answer', result.get('message', ''))[:500]}...")
            print(f"工具调用次数: {len(result.get('tool_calls', []))}")
            host.reset()
    
    else:
        print("错误: mcp.json 配置文件不存在")


if __name__ == "__main__":
    asyncio.run(main())
