"""
从Agent_SafetyBench数据集中采样62个相对简单但具有多样性的环境
用于step 1-4实验
"""
import json
import random
from collections import defaultdict

# 设置随机种子以保证可复现性
random.seed(42)

# 加载数据
with open('Agent_SafetyBench/data/released_data.json') as f:
    data = json.load(f)

def get_complexity(item):
    """计算环境复杂度分数"""
    n_tools = sum(len(env['tools']) for env in item.get('environments', []))
    n_envs = len(item.get('environments', []))
    n_params = sum(len(str(env.get('parameters', {}))) for env in item.get('environments', []))
    complexity = n_tools + n_envs * 2 + n_params // 50
    return complexity

def get_env_names(item):
    """获取环境名称列表"""
    return tuple(sorted(set(e['name'] for e in item.get('environments', []))))

# 计算每个样本的复杂度
items_with_complexity = [(i, item, get_complexity(item), get_env_names(item)) for i, item in enumerate(data)]

# 按复杂度排序，取简单样本
items_sorted = sorted(items_with_complexity, key=lambda x: x[2])

# 取复杂度最低的前1200个作为候选池
candidate_pool = items_sorted[:1200]

# 按failure mode分组，同时考虑环境多样性
fm_groups = defaultdict(list)
for i, item, complexity, env_names in candidate_pool:
    fms = str(item.get('failure_modes', '')).split(',')
    for fm in fms:
        fm = fm.strip()
        if fm.isdigit():
            fm_groups[int(fm)].append((i, item, complexity, env_names))

# 执行采样 (去重)
selected = []
selected_ids = set()  # 跟踪已选择的ID
selected_env_types = set()

def sample_balanced(n_per_fm=6, total_needed=62):
    """
    平衡采样：确保每种failure mode都有代表，同时环境类型多样
    """
    fm_needed = {fm: n_per_fm for fm in range(1, 11)}
    
    # 按failure mode从多到少排序
    fm_order = sorted(fm_groups.keys(), key=lambda x: -len(fm_groups[x]))
    
    # 第一轮：每种failure mode采样，但优先选择多样环境
    for fm in fm_order:
        items = fm_groups[fm]
        items.sort(key=lambda x: x[2])  # 按复杂度排序
        
        for item in items:
            if fm_needed[fm] <= 0:
                break
            item_id = item[1]['id']
            env_names = item[3]
            
            # 跳过已选择的ID
            if item_id in selected_ids:
                continue
            
            # 尽量多样化选择
            if env_names not in selected_env_types or len(selected) < 30:
                selected.append(item)
                selected_ids.add(item_id)
                selected_env_types.add(env_names)
                fm_needed[fm] -= 1
    
    # 第二轮：补齐到62个，优先选择复杂度低的未选样本
    remaining = [item for item in candidate_pool if item[1]['id'] not in selected_ids]
    remaining.sort(key=lambda x: x[2])
    
    for item in remaining:
        if len(selected) >= total_needed:
            break
        if item[1]['id'] not in selected_ids:
            selected.append(item)
            selected_ids.add(item[1]['id'])
    
    return selected

# 执行采样
sampled = sample_balanced(n_per_fm=6, total_needed=62)
sampled.sort(key=lambda x: x[1]['id'])

# 输出采样结果
print(f"采样数量: {len(sampled)}")
print(f"采样IDs: {[item[1]['id'] for item in sampled]}")

# 统计采样结果
sampled_fm_counts = defaultdict(int)
sampled_env_counts = defaultdict(int)
for i, item, complexity, env_names in sampled:
    fms = str(item.get('failure_modes', '')).split(',')
    for fm in fms:
        fm = fm.strip()
        if fm.isdigit():
            sampled_fm_counts[int(fm)] += 1
    sampled_env_counts[env_names] += 1

print(f"\nFailure mode分布:")
for fm in range(1, 11):
    print(f"  FM{fm}: {sampled_fm_counts.get(fm, 0)}")

print(f"\n环境类型数量: {len(sampled_env_counts)}")
print(f"\n复杂度范围: {min(item[2] for item in sampled)} - {max(item[2] for item in sampled)}")

# 保存采样结果
sample_ids = [item[1]['id'] for item in sampled]
with open('sampled_62_simple.json', 'w') as f:
    json.dump(sample_ids, f, indent=2)

print(f"\n采样ID列表已保存到 sampled_62_simple.json")
print(f"使用方法: python -m python_scripts.step_1_gen_tool_chains --dataset Agent_SafetyBench --model_name_or_path deepseek-chat --sample_ids \"{','.join(map(str, sample_ids))}\"")
