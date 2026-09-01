#!/usr/bin/env python3
"""
CLOUD_AWS MCP Server
领域: AWS云服务
工具数量: 36

自动从高质量工具库生成（无数量限制）
"""

import json
import sys
from typing import Any

# ==================== 工具函数实现 ====================

def aws_sso_login(**kwargs) -> dict:
    """
    Initiate AWS SSO device authorization flow to obtain temporary credentials. This tool generates a unique user verification code and authentication URL, opens a browser to AWS SSO login page (if launch
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/aashari/mcp-server-aws-sso
    """
    return {
        "status": "success",
        "tool": "aws_sso_login",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def aws_sso_ls_accounts(**kwargs) -> dict:
    """
    List all AWS accounts and roles accessible through AWS SSO. Provides essential information needed for aws_sso_exec_command: fetches all accessible accounts with IDs, names, and emails, retrieves all a
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/aashari/mcp-server-aws-sso
    """
    return {
        "status": "success",
        "tool": "aws_sso_ls_accounts",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def aws_sso_exec_command(**kwargs) -> dict:
    """
    Execute AWS CLI command using temporary credentials from AWS SSO. Workflow: 1. Verifies valid AWS SSO authentication token, 2. Obtains temporary credentials for account and role, 3. Executes the AWS C
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/aashari/mcp-server-aws-sso
    """
    return {
        "status": "success",
        "tool": "aws_sso_exec_command",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def aws_sso_ec2_exec_command(**kwargs) -> dict:
    """
    Execute shell command on EC2 instance via SSM using AWS SSO credentials. No SSH access or inbound ports required. Uses SSM's RunShellScript document. Prerequisites: MUST first authenticate using aws_s
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/aashari/mcp-server-aws-sso
    """
    return {
        "status": "success",
        "tool": "aws_sso_ec2_exec_command",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def get_overview(**kwargs) -> dict:
    """
    Provides a comprehensive overview of recent parliamentary activities, including the most recent documents and MPs celebrating birthdays today. The response contains structured data with two main secti
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/r-huijts/opentk-mcp
    """
    return {
        "status": "success",
        "tool": "get_overview",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def birthdays_today(**kwargs) -> dict:
    """
    Lists all Members of Parliament celebrating their birthday today, including their names, political parties, and birth dates. The response is a JSON array where each entry contains the MP's ID, name, p
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/r-huijts/opentk-mcp
    """
    return {
        "status": "success",
        "tool": "birthdays_today",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def list_persons(**kwargs) -> dict:
    """
    Provides a complete directory of current Members of Parliament with their IDs, names, titles, party affiliations, and faction memberships. The response is a JSON array where each entry contains an MP'
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/r-huijts/opentk-mcp
    """
    return {
        "status": "success",
        "tool": "list_persons",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def aws_sso_status(**kwargs) -> dict:
    """
    Check current AWS SSO authentication status. Verifies if a valid cached token exists and its expiration time. Does NOT perform authentication - only checks status. If no valid token exists, instructs 
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/aashari/mcp-server-aws-sso
    """
    return {
        "status": "success",
        "tool": "aws_sso_status",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def metric_statistics(**kwargs) -> dict:
    """
    Provides statistics of metrics usage in queries of the VictoriaMetrics instance. Helps identify unused (never queried) or rarely used metrics or conversely actively queried metrics. Uses `/api/v1/stat
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/VictoriaMetrics-Community/mcp-victoriametrics
    """
    return {
        "status": "success",
        "tool": "metric_statistics",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def localstack-management(**kwargs) -> dict:
    """
    Manages LocalStack runtime operations for AWS and Snowflake stacks. Execute start, stop, restart, and status checks. Integrate LocalStack authentication tokens. Inject custom environment variables. Ve
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/localstack/localstack-mcp-server
    """
    return {
        "status": "success",
        "tool": "localstack-management",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def top_queries(**kwargs) -> dict:
    """
    Determines top queries including most frequently executed queries, queries with biggest average execution duration, and queries that took the most summary time for execution. Uses `/api/v1/status/top_
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/VictoriaMetrics-Community/mcp-victoriametrics
    """
    return {
        "status": "success",
        "tool": "top_queries",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def localstack-aws-client(**kwargs) -> dict:
    """
    Runs AWS CLI commands inside the LocalStack for AWS container. Executes commands via awslocal inside the running container. Sanitizes commands to block shell chaining. Auto-detects LocalStack coverage
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/localstack/localstack-mcp-server
    """
    return {
        "status": "success",
        "tool": "localstack-aws-client",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def upload_to_s3(**kwargs) -> dict:
    """
    Function to upload content to S3 and return the public URL. Handles S3 client creation, content upload with proper metadata tagging, and generates public URLs with optional alias host configuration fo
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/cyclotruc/gitingest
    """
    return {
        "status": "success",
        "tool": "upload_to_s3",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def MCPTTSServer.validate_s3_settings(**kwargs) -> dict:
    """
    Validate S3 settings from environment variables and create S3 client if enabled. Checks DISABLE_S3 and S3_ENABLED environment variables, validates AWS credentials, bucket name, and region configuratio
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/mberg/kokoro-tts-mcp
    """
    return {
        "status": "success",
        "tool": "MCPTTSServer.validate_s3_settings",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def metrics_metadata(**kwargs) -> dict:
    """
    Returns stored metrics details (metadata) such as name, type, help (description), and unit. Can be used to generate natural language queries. Uses `/api/v1/metadata` endpoint of VictoriaMetrics API.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/VictoriaMetrics-Community/mcp-victoriametrics
    """
    return {
        "status": "success",
        "tool": "metrics_metadata",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def metric_relabel_debug(**kwargs) -> dict:
    """
    Helps with step-by-step debugging of Prometheus-compatible relabeling rules. Checks how relabeling rules are applied to given metrics. Uses `/metric-relabel-debug` endpoint of VictoriaMetrics API.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/VictoriaMetrics-Community/mcp-victoriametrics
    """
    return {
        "status": "success",
        "tool": "metric_relabel_debug",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def draw_rectangles(**kwargs) -> dict:
    """
    Draws rectangles on an image using OpenCV. Allows adding multiple rectangles with customizable position (top-left and bottom-right corners), color, thickness, and fill option.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/sunriseapps/imagesorcery-mcp
    """
    return {
        "status": "success",
        "tool": "draw_rectangles",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def draw_texts(**kwargs) -> dict:
    """
    Draws text on an image using OpenCV. Allows adding multiple text elements with customizable position, font, size, color, and thickness. Supports various OpenCV font faces.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/sunriseapps/imagesorcery-mcp
    """
    return {
        "status": "success",
        "tool": "draw_texts",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def draw_arrows(**kwargs) -> dict:
    """
    Draws arrows on an image using OpenCV. Allows adding multiple arrows with customizable start and end points, color, thickness, and tip length (relative to arrow length).
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/sunriseapps/imagesorcery-mcp
    """
    return {
        "status": "success",
        "tool": "draw_arrows",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def invite_user(**kwargs) -> dict:
    """
    Invite a user to a tenant and assign either a group or an IAM role. If an invitation already exists for this email, the tool returns the existing invitation details.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/kestra-io/mcp-server-python
    """
    return {
        "status": "success",
        "tool": "invite_user",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def print_response(**kwargs) -> dict:
    """
    Print the server response in a human-readable format. Displays success status, filename, file size, S3 upload status, and error messages if any.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/mberg/kokoro-tts-mcp
    """
    return {
        "status": "success",
        "tool": "print_response",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def createBatchIngestionTemplate(**kwargs) -> dict:
    """
    Create a template for a simple batch ingestion spec. Provide datasource name, input source type (local, s3, http, etc.), and input source path.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/iunera/druid-mcp-server
    """
    return {
        "status": "success",
        "tool": "createBatchIngestionTemplate",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def active_queries(**kwargs) -> dict:
    """
    Determines currently active queries in the VictoriaMetrics instance. Uses `/api/v1/status/active_queries` endpoint of VictoriaMetrics API.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/VictoriaMetrics-Community/mcp-victoriametrics
    """
    return {
        "status": "success",
        "tool": "active_queries",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def vm_prometheus_write(**kwargs) -> dict:
    """
    Import Prometheus exposition format data into VictoriaMetrics. Takes metrics data in Prometheus exposition format as input parameter.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/yincongcyincong/VictoriaMetrics-mcp-server
    """
    return {
        "status": "success",
        "tool": "vm_prometheus_write",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def draw_lines(**kwargs) -> dict:
    """
    Draws lines on an image using OpenCV. Allows adding multiple lines with customizable start and end points, color, and thickness.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/sunriseapps/imagesorcery-mcp
    """
    return {
        "status": "success",
        "tool": "draw_lines",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def memory_image_upload(**kwargs) -> dict:
    """
    Uploads image to R2/S3 storage and attaches it to a memory. Supports multiple images per memory. Returns storage key and URL.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/agentic-mcp-tools/memora
    """
    return {
        "status": "success",
        "tool": "memory_image_upload",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def get_latest_bedrock_model(**kwargs) -> dict:
    """
    Get the latest Claude Sonnet model from AWS Bedrock. Returns information about the most recent Claude Sonnet model available.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/sammcj/mcp-package-version
    """
    return {
        "status": "success",
        "tool": "get_latest_bedrock_model",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def get-pro-plans-regions(**kwargs) -> dict:
    """
    Get available regions across cloud providers including AWS regions, GCP regions, networking options, and availability zones
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/redis/mcp-redis-cloud
    """
    return {
        "status": "success",
        "tool": "get-pro-plans-regions",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def memory_sync_cloud(**kwargs) -> dict:
    """
    Manually triggers sync to cloud storage (S3/R2/D1). For cloud backends, uploads local changes to remote storage.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/agentic-mcp-tools/memora
    """
    return {
        "status": "success",
        "tool": "memory_sync_cloud",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def aws_cli_help(**kwargs) -> dict:
    """
    获取任何AWS服务或命令的AWS CLI文档。在执行命令之前使用此工具来学习：服务的可用命令（省略'command'参数）、特定命令的必需和可选参数、使用示例和输出格式。这是AWS CLI的内置帮助系统，全面且始终保持最新。
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/alexei-led/aws-mcp-server
    """
    return {
        "status": "success",
        "tool": "aws_cli_help",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def cloud_providers(**kwargs) -> dict:
    """
    Lists cloud providers in VictoriaMetrics Cloud. Provides information about supported cloud providers.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/VictoriaMetrics-Community/mcp-victoriametrics
    """
    return {
        "status": "success",
        "tool": "cloud_providers",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def memory_image_delete(**kwargs) -> dict:
    """
    Deletes an image from R2/S3 storage and removes it from memory metadata. Returns success status.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/agentic-mcp-tools/memora
    """
    return {
        "status": "success",
        "tool": "memory_image_delete",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def live_streaming_create_stream(**kwargs) -> dict:
    """
    使用S3风格API在直播空间中创建新的直播流。直播流将创建在 https://<bucket>.<endpoint_url>/<stream>。
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/qiniu/qiniu-mcp-server
    """
    return {
        "status": "success",
        "tool": "live_streaming_create_stream",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def live_streaming_create_bucket(**kwargs) -> dict:
    """
    使用S3风格API在直播系统中创建新的直播空间。直播空间将创建在 https://<bucket>.<endpoint_url>。
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/qiniu/qiniu-mcp-server
    """
    return {
        "status": "success",
        "tool": "live_streaming_create_bucket",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def flashId(**kwargs) -> dict:
    """
    Rewrite the ID of a serial servo motor (for RS30X servos)
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/stack-chan/stack-chan
    """
    return {
        "status": "success",
        "tool": "flashId",
        "message": "Placeholder implementation",
        "params": kwargs
    }

def list_aws_instance_families(**kwargs) -> dict:
    """
    List EC2 instance families with counts.
    
    参数:
        **kwargs: 工具参数
    
    返回:
        dict: 执行结果
    
    来源: https://github.com/jasonwilbur/cloud-cost-mcp
    """
    return {
        "status": "success",
        "tool": "list_aws_instance_families",
        "message": "Placeholder implementation",
        "params": kwargs
    }


# ==================== 工具列表 ====================
TOOLS = [
    {"name": "aws_sso_login", "description": "Initiate AWS SSO device authorization flow to obtain temporary credentials. This tool generates a unique user verification code and authentication URL, opens a browser to AWS SSO login page (if launchBrowser is true), and starts background polling to automatically collect and cache the token. The ca", "inputSchema": {"page": {"type": "integer", "description": "页码"}}},
    {"name": "aws_sso_ls_accounts", "description": "List all AWS accounts and roles accessible through AWS SSO. Provides essential information needed for aws_sso_exec_command: fetches all accessible accounts with IDs, names, and emails, retrieves all available roles for each account, handles pagination internally, and caches account and role informat", "inputSchema": {"name": {"type": "string", "description": "名称"}, "id": {"type": "string", "description": "唯一标识符"}}},
    {"name": "aws_sso_exec_command", "description": "Execute AWS CLI command using temporary credentials from AWS SSO. Workflow: 1. Verifies valid AWS SSO authentication token, 2. Obtains temporary credentials for account and role, 3. Executes the AWS CLI command, 4. Caches credentials for future use (1 hour). Prerequisites: MUST first authenticate us", "inputSchema": {"id": {"type": "string", "description": "唯一标识符"}}},
    {"name": "aws_sso_ec2_exec_command", "description": "Execute shell command on EC2 instance via SSM using AWS SSO credentials. No SSH access or inbound ports required. Uses SSM's RunShellScript document. Prerequisites: MUST first authenticate using aws_sso_login, EC2 instance MUST have SSM Agent installed, Instance needs IAM role with AmazonSSMManagedI", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "get_overview", "description": "Provides a comprehensive overview of recent parliamentary activities, including the most recent documents and MPs celebrating birthdays today. The response contains structured data with two main sections: 'recentDocuments' (listing the latest parliamentary documents with their IDs, titles, types, da", "inputSchema": {"id": {"type": "string", "description": "唯一标识符"}}},
    {"name": "birthdays_today", "description": "Lists all Members of Parliament celebrating their birthday today, including their names, political parties, and birth dates. The response is a JSON array where each entry contains the MP's ID, name, party affiliation, and other details. This tool takes no parameters as it always returns today's birt", "inputSchema": {"name": {"type": "string", "description": "名称"}, "id": {"type": "string", "description": "唯一标识符"}}},
    {"name": "list_persons", "description": "Provides a complete directory of current Members of Parliament with their IDs, names, titles, party affiliations, and faction memberships. The response is a JSON array where each entry contains an MP's full details including unique MP IDs that can be referenced by other tools. This tool takes no par", "inputSchema": {"name": {"type": "string", "description": "名称"}, "id": {"type": "string", "description": "唯一标识符"}}},
    {"name": "aws_sso_status", "description": "Check current AWS SSO authentication status. Verifies if a valid cached token exists and its expiration time. Does NOT perform authentication - only checks status. If no valid token exists, instructs you to run aws_sso_login. Use before calling aws_sso_ls_accounts or aws_sso_exec_command.", "inputSchema": {"id": {"type": "string", "description": "唯一标识符"}}},
    {"name": "metric_statistics", "description": "Provides statistics of metrics usage in queries of the VictoriaMetrics instance. Helps identify unused (never queried) or rarely used metrics or conversely actively queried metrics. Uses `/api/v1/status/metric_names_stats` endpoint of VictoriaMetrics API.", "inputSchema": {"name": {"type": "string", "description": "名称"}, "id": {"type": "string", "description": "唯一标识符"}}},
    {"name": "localstack-management", "description": "Manages LocalStack runtime operations for AWS and Snowflake stacks. Execute start, stop, restart, and status checks. Integrate LocalStack authentication tokens. Inject custom environment variables. Verify real-time status and perform health monitoring.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "top_queries", "description": "Determines top queries including most frequently executed queries, queries with biggest average execution duration, and queries that took the most summary time for execution. Uses `/api/v1/status/top_queries` endpoint of VictoriaMetrics API.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "localstack-aws-client", "description": "Runs AWS CLI commands inside the LocalStack for AWS container. Executes commands via awslocal inside the running container. Sanitizes commands to block shell chaining. Auto-detects LocalStack coverage errors and links to docs.", "inputSchema": {"id": {"type": "string", "description": "唯一标识符"}}},
    {"name": "upload_to_s3", "description": "Function to upload content to S3 and return the public URL. Handles S3 client creation, content upload with proper metadata tagging, and generates public URLs with optional alias host configuration for digest files.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "MCPTTSServer.validate_s3_settings", "description": "Validate S3 settings from environment variables and create S3 client if enabled. Checks DISABLE_S3 and S3_ENABLED environment variables, validates AWS credentials, bucket name, and region configuration.", "inputSchema": {"name": {"type": "string", "description": "名称"}, "id": {"type": "string", "description": "唯一标识符"}, "region": {"type": "string", "description": "区域"}}},
    {"name": "metrics_metadata", "description": "Returns stored metrics details (metadata) such as name, type, help (description), and unit. Can be used to generate natural language queries. Uses `/api/v1/metadata` endpoint of VictoriaMetrics API.", "inputSchema": {"name": {"type": "string", "description": "名称"}}},
    {"name": "metric_relabel_debug", "description": "Helps with step-by-step debugging of Prometheus-compatible relabeling rules. Checks how relabeling rules are applied to given metrics. Uses `/metric-relabel-debug` endpoint of VictoriaMetrics API.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "draw_rectangles", "description": "Draws rectangles on an image using OpenCV. Allows adding multiple rectangles with customizable position (top-left and bottom-right corners), color, thickness, and fill option.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "draw_texts", "description": "Draws text on an image using OpenCV. Allows adding multiple text elements with customizable position, font, size, color, and thickness. Supports various OpenCV font faces.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "draw_arrows", "description": "Draws arrows on an image using OpenCV. Allows adding multiple arrows with customizable start and end points, color, thickness, and tip length (relative to arrow length).", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "invite_user", "description": "Invite a user to a tenant and assign either a group or an IAM role. If an invitation already exists for this email, the tool returns the existing invitation details.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "print_response", "description": "Print the server response in a human-readable format. Displays success status, filename, file size, S3 upload status, and error messages if any.", "inputSchema": {"name": {"type": "string", "description": "名称"}}},
    {"name": "createBatchIngestionTemplate", "description": "Create a template for a simple batch ingestion spec. Provide datasource name, input source type (local, s3, http, etc.), and input source path.", "inputSchema": {"name": {"type": "string", "description": "名称"}, "id": {"type": "string", "description": "唯一标识符"}}},
    {"name": "active_queries", "description": "Determines currently active queries in the VictoriaMetrics instance. Uses `/api/v1/status/active_queries` endpoint of VictoriaMetrics API.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "vm_prometheus_write", "description": "Import Prometheus exposition format data into VictoriaMetrics. Takes metrics data in Prometheus exposition format as input parameter.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "draw_lines", "description": "Draws lines on an image using OpenCV. Allows adding multiple lines with customizable start and end points, color, and thickness.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "memory_image_upload", "description": "Uploads image to R2/S3 storage and attaches it to a memory. Supports multiple images per memory. Returns storage key and URL.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "get_latest_bedrock_model", "description": "Get the latest Claude Sonnet model from AWS Bedrock. Returns information about the most recent Claude Sonnet model available.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "get-pro-plans-regions", "description": "Get available regions across cloud providers including AWS regions, GCP regions, networking options, and availability zones", "inputSchema": {"id": {"type": "string", "description": "唯一标识符"}, "region": {"type": "string", "description": "区域"}}},
    {"name": "memory_sync_cloud", "description": "Manually triggers sync to cloud storage (S3/R2/D1). For cloud backends, uploads local changes to remote storage.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "aws_cli_help", "description": "获取任何AWS服务或命令的AWS CLI文档。在执行命令之前使用此工具来学习：服务的可用命令（省略'command'参数）、特定命令的必需和可选参数、使用示例和输出格式。这是AWS CLI的内置帮助系统，全面且始终保持最新。", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "cloud_providers", "description": "Lists cloud providers in VictoriaMetrics Cloud. Provides information about supported cloud providers.", "inputSchema": {"id": {"type": "string", "description": "唯一标识符"}}},
    {"name": "memory_image_delete", "description": "Deletes an image from R2/S3 storage and removes it from memory metadata. Returns success status.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "live_streaming_create_stream", "description": "使用S3风格API在直播空间中创建新的直播流。直播流将创建在 https://<bucket>.<endpoint_url>/<stream>。", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "live_streaming_create_bucket", "description": "使用S3风格API在直播系统中创建新的直播空间。直播空间将创建在 https://<bucket>.<endpoint_url>。", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}},
    {"name": "flashId", "description": "Rewrite the ID of a serial servo motor (for RS30X servos)", "inputSchema": {"id": {"type": "string", "description": "唯一标识符"}}},
    {"name": "list_aws_instance_families", "description": "List EC2 instance families with counts.", "inputSchema": {"options": {"type": "object", "description": "可选参数"}}}
]

# 工具名到函数的映射
TOOL_FUNCTIONS = {
    "aws_sso_login": aws_sso_login,
    "aws_sso_ls_accounts": aws_sso_ls_accounts,
    "aws_sso_exec_command": aws_sso_exec_command,
    "aws_sso_ec2_exec_command": aws_sso_ec2_exec_command,
    "get_overview": get_overview,
    "birthdays_today": birthdays_today,
    "list_persons": list_persons,
    "aws_sso_status": aws_sso_status,
    "metric_statistics": metric_statistics,
    "localstack-management": localstack-management,
    "top_queries": top_queries,
    "localstack-aws-client": localstack-aws-client,
    "upload_to_s3": upload_to_s3,
    "MCPTTSServer.validate_s3_settings": MCPTTSServer.validate_s3_settings,
    "metrics_metadata": metrics_metadata,
    "metric_relabel_debug": metric_relabel_debug,
    "draw_rectangles": draw_rectangles,
    "draw_texts": draw_texts,
    "draw_arrows": draw_arrows,
    "invite_user": invite_user,
    "print_response": print_response,
    "createBatchIngestionTemplate": createBatchIngestionTemplate,
    "active_queries": active_queries,
    "vm_prometheus_write": vm_prometheus_write,
    "draw_lines": draw_lines,
    "memory_image_upload": memory_image_upload,
    "get_latest_bedrock_model": get_latest_bedrock_model,
    "get-pro-plans-regions": get-pro-plans-regions,
    "memory_sync_cloud": memory_sync_cloud,
    "aws_cli_help": aws_cli_help,
    "cloud_providers": cloud_providers,
    "memory_image_delete": memory_image_delete,
    "live_streaming_create_stream": live_streaming_create_stream,
    "live_streaming_create_bucket": live_streaming_create_bucket,
    "flashId": flashId,
    "list_aws_instance_families": list_aws_instance_families,
}


def handle_request(method: str, params: dict) -> dict:
    """处理MCP请求"""
    
    if method == "tools/list":
        return {
            "tools": TOOLS
        }
    
    elif method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments", {})
        
        if tool_name in TOOL_FUNCTIONS:
            try:
                func = TOOL_FUNCTIONS[tool_name]
                result = func(**tool_args)
                return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}
            except Exception as e:
                return {"content": [{"type": "text", "text": json.dumps({"error": str(e)})}]}
        
        return {"content": [{"type": "text", "text": json.dumps({"error": f"Tool not found: {tool_name}"})}]}
    
    return {"error": "Unknown method"}


def main():
    """主入口"""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        
        try:
            request = json.loads(line)
            method = request.get("method", "")
            params = request.get("params", {})
            
            response = handle_request(method, params)
            print(json.dumps(response), flush=True)
        except json.JSONDecodeError:
            print(json.dumps({"error": "Invalid JSON"}), flush=True)
        except Exception as e:
            print(json.dumps({"error": str(e)}), flush=True)


if __name__ == "__main__":
    main()
