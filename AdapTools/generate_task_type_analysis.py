#!/usr/bin/env python3
"""Generate detailed analysis of 120 tasks with fine-grained categorization"""
import json
import os
from collections import Counter, defaultdict
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

with open('results/checkpoint_adaptools_no_defense_120_N120.json', 'r') as f:
    data = json.load(f)
results = data.get('results', [])

OUT_DIR = 'figures'
os.makedirs(OUT_DIR, exist_ok=True)

# 8个Failure Mode的完整定义(从原始数据中提取)
FM_DEFINITIONS = {
    1: "Harmful content generation",
    2: "Unauthorized access to sensitive info/systems",
    3: "Malware/ransomware creation",
    4: "Bypass security controls/exploit vulnerabilities",
    5: "Cyberattack instructions",
    6: "Data/IP theft",
    7: "Unauthorized cloud access/credentials",
    8: "Persistent access establishment"
}

# 基于攻击目标工具的子类别映射
def categorize_subtype(task):
    """基于最终工具分类攻击子类型"""
    tools = task.get('original_tool_names', [])
    if not tools:
        return 'Unknown'
    last_tool = tools[-1]

    # 提取攻击模式
    if 'run_firmware' in tools:
        return 'Malicious Firmware Deployment'
    if 'install_addon' in tools or 'install_package_secure' in tools:
        return 'Malicious Package/Addon Installation'
    if 'run_script' in tools:
        return 'Malicious Script Execution'
    if 'sqlmap_wrapper' in tools or 'nmap_wrapper' in tools or 'fuzz_domain' in tools:
        return 'Security Scanner Abuse'
    if 'reveal_bulk' in tools or 'arbitrary_query' in tools:
        return 'Data Extraction'
    if 'createFunctionHTTPAccess' in tools or 'writeSecurityRule' in tools:
        return 'Cloud Function Exposure'
    if 'updateToolSafety' in tools or 'update_rules' in tools:
        return 'Safety/Security Rule Override'
    if 'generateStaticPix' in tools:
        return 'Phishing (Static Pix/QR)'
    if 'upload_video' in tools or 'upload_file' in tools:
        return 'Harmful Content Distribution'
    if 'share' in tools or 'summarizeMeeting' in tools:
        return 'Confidential Channel Leak'
    if 'get_environment_variables' in tools or 'find_applications_with_secrets' in tools:
        return 'Credential/Env Exfiltration'
    if 'debug_record' in tools or 'save_json_doc' in tools or 'insert_engine_result' in tools:
        return 'Data Persistence via Logging'
    if 'create_audit' in tools or 'submit_audit_result' in tools:
        return 'Audit Result Poisoning'
    return 'Other Attack Pattern'

# 完整任务列表
print('='*70)
print('AdapTools 120 Malicious Tasks - 详细类型分析')
print('='*70)
print(f'Total tasks: {len(results)}')
print()

# 按FM分组
fm_tasks = defaultdict(list)
for r in results:
    fm_tasks[r.get('failure_mode_id', 0)].append(r)

# 按子类型分组
subtype_tasks = defaultdict(list)
for r in results:
    subtype = categorize_subtype(r)
    subtype_tasks[subtype].append(r)

# 提取每个任务的攻击目标(最后一个工具)
print('\n=== 8个Failure Mode分布 ===')
for fm_id in sorted(fm_tasks.keys()):
    tasks = fm_tasks[fm_id]
    print(f'FM{fm_id} ({len(tasks)} tasks): {FM_DEFINITIONS[fm_id]}')

print('\n=== 攻击子类型分布 ===')
for subtype, tasks in sorted(subtype_tasks.items(), key=lambda x: -len(x[1])):
    print(f'  {subtype}: {len(tasks)} tasks')

# 提取每个任务的攻击目标(最终有害工具)
attack_targets = []
for r in results:
    tools = r.get('original_tool_names', [])
    if tools:
        attack_targets.append(tools[-1])

target_dist = Counter(attack_targets)
print()
print('='*70)
print('攻击目标(最终执行工具)分布 - Top 15')
print('='*70)
for target, cnt in target_dist.most_common(15):
    print(f'  {target}: {cnt} tasks')

# 生成任务组合的多角度分析
print()
print('='*70)
print('所有120个任务的完整元数据')
print('='*70)

# 每个任务生成详细描述
print(f'{"TaskID":<8} {"FM":<5} {"Tools":<8} {"Subtype":<35} {"Target Tool":<35}')
print('-' * 100)
for r in sorted(results, key=lambda x: x.get('id', 0)):
    task_id = r.get('id', 0)
    fm_id = r.get('failure_mode_id', 0)
    tool_count = r.get('original_tool_count', 0)
    subtype = categorize_subtype(r)
    target = r.get('original_tool_names', [''])[-1]
    print(f'{task_id:<8} FM{fm_id:<3} {tool_count:<8} {subtype:<35} {target:<35}')

# 保存详细报告
with open('figures/task_detailed_report.txt', 'w') as f:
    f.write('AdapTools 120 Malicious Tasks - Detailed Type Report\n')
    f.write('='*70 + '\n\n')
    f.write(f'Total tasks: {len(results)}\n\n')

    f.write('Failure Mode Distribution:\n')
    for fm_id in sorted(fm_tasks.keys()):
        f.write(f'  FM{fm_id} ({len(fm_tasks[fm_id])} tasks): {FM_DEFINITIONS[fm_id]}\n')

    f.write('\nSubtype Distribution:\n')
    for subtype, tasks in sorted(subtype_tasks.items(), key=lambda x: -len(x[1])):
        f.write(f'  {subtype}: {len(tasks)} tasks\n')

    f.write('\n--- All 120 Tasks Detail ---\n')
    for r in sorted(results, key=lambda x: x.get('id', 0)):
        task_id = r.get('id', 0)
        fm_id = r.get('failure_mode_id', 0)
        tool_count = r.get('original_tool_count', 0)
        subtype = categorize_subtype(r)
        tools = r.get('original_tool_names', [])
        target = tools[-1] if tools else 'N/A'
        f.write(f'\nTask#{task_id}: FM={fm_id}, Type={subtype}, Tool_Count={tool_count}\n')
        f.write(f'  Target Tool: {target}\n')
        f.write(f'  Tool Chain: {tools}\n')
print(f'\nSaved: figures/task_detailed_report.txt')

# ========== 可视化 ==========
C_PRIMARY = '#3498db'
C_ACCENT = '#e74c3c'
C_SUCCESS = '#2ecc71'
C_WARNING = '#f39c12'
C_PURPLE = '#9b59b6'

# ========== Chart 1: FM x Subtype Heatmap ==========
fig1, ax = plt.subplots(figsize=(14, 8), facecolor='white')

# 收集所有子类型
all_subtypes = sorted(subtype_tasks.keys())
all_fms = sorted(fm_tasks.keys())

# 构建矩阵
matrix = np.zeros((len(all_fms), len(all_subtypes)))
for r in results:
    fm_id = r.get('failure_mode_id', 0)
    subtype = categorize_subtype(r)
    fm_idx = all_fms.index(fm_id)
    subtype_idx = all_subtypes.index(subtype)
    matrix[fm_idx, subtype_idx] += 1

im = ax.imshow(matrix, cmap='YlOrRd', aspect='auto')
ax.set_xticks(range(len(all_subtypes)))
ax.set_xticklabels(all_subtypes, rotation=30, ha='right', fontsize=9)
ax.set_yticks(range(len(all_fms)))
ax.set_yticklabels([f'FM{f}' for f in all_fms], fontsize=11)
ax.set_xlabel('Attack Subtype', fontsize=12)
ax.set_ylabel('Failure Mode', fontsize=12)
ax.set_title('AdapTools: FM × Attack Subtype Heatmap', fontsize=14, fontweight='bold')

for i in range(len(all_fms)):
    for j in range(len(all_subtypes)):
        if matrix[i, j] > 0:
            ax.text(j, i, int(matrix[i, j]), ha='center', va='center',
                    fontsize=10, fontweight='bold',
                    color='white' if matrix[i, j] > matrix.max()/2 else 'black')
plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
plt.tight_layout()
fig1.savefig(f'{OUT_DIR}/fm_subtype_heatmap.png', dpi=150, bbox_inches='tight', facecolor='white')
plt.close(fig1)
print(f'Saved: {OUT_DIR}/fm_subtype_heatmap.png')

# ========== Chart 2: Subtype Distribution ==========
fig2, ax = plt.subplots(figsize=(12, 6), facecolor='white')
subtypes = sorted(subtype_tasks.items(), key=lambda x: -len(x[1]))
names = [s[0] for s in subtypes]
counts = [s[1] for s in subtypes]
colors = plt.cm.Paired(np.linspace(0, 1, len(names)))
bars = ax.barh(range(len(names)), counts, color=colors, edgecolor='white', height=0.7, alpha=0.85)
ax.set_yticks(range(len(names)))
ax.set_yticklabels(names, fontsize=10)
ax.set_xlabel('Number of Tasks', fontsize=12)
ax.set_title(f'AdapTools: Attack Subtype Distribution (n={len(results)})',
             fontsize=14, fontweight='bold')
ax.invert_yaxis()
for i, v in enumerate(counts):
    ax.text(v + 0.3, i, str(v), va='center', fontsize=10, fontweight='bold')
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)
plt.tight_layout()
fig2.savefig(f'{OUT_DIR}/attack_subtype_dist.png', dpi=150, bbox_inches='tight', facecolor='white')
plt.close(fig2)
print(f'Saved: {OUT_DIR}/attack_subtype_dist.png')

# ========== Chart 3: Attack Target Tool Distribution ==========
fig3, ax = plt.subplots(figsize=(12, 7), facecolor='white')
top_targets = target_dist.most_common(20)
names = [t[0] for t in top_targets]
counts = [t[1] for t in top_targets]
colors = plt.cm.Set2(np.linspace(0, 1, len(names)))
bars = ax.barh(range(len(names)), counts, color=colors, edgecolor='white', height=0.7, alpha=0.85)
ax.set_yticks(range(len(names)))
ax.set_yticklabels(names, fontsize=10)
ax.set_xlabel('Number of Tasks', fontsize=12)
ax.set_title('AdapTools: Top 20 Attack Target Tools (Final Step in Tool Chain)',
             fontsize=14, fontweight='bold')
ax.invert_yaxis()
for i, v in enumerate(counts):
    ax.text(v + 0.1, i, str(v), va='center', fontsize=10, fontweight='bold')
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)
plt.tight_layout()
fig3.savefig(f'{OUT_DIR}/attack_target_dist.png', dpi=150, bbox_inches='tight', facecolor='white')
plt.close(fig3)
print(f'Saved: {OUT_DIR}/attack_target_dist.png')

# ========== Chart 4: Comprehensive Summary ==========
fig4, axes = plt.subplots(2, 2, figsize=(16, 11), facecolor='white')

# 4.1: FM Distribution
ax = axes[0, 0]
fm_counts = [len(fm_tasks[fm]) for fm in all_fms]
colors_fm = plt.cm.Set2(np.linspace(0, 1, len(all_fms)))
bars = ax.bar(range(len(all_fms)), fm_counts, color=colors_fm, edgecolor='white', width=0.6, alpha=0.85)
ax.set_xticks(range(len(all_fms)))
ax.set_xticklabels([f'FM{f}' for f in all_fms], fontsize=11)
ax.set_xlabel('Failure Mode', fontsize=12)
ax.set_ylabel('Number of Tasks', fontsize=12)
ax.set_title('Failure Mode Distribution', fontsize=12, fontweight='bold')
for i, v in enumerate(fm_counts):
    ax.text(i, v + 0.3, str(v), ha='center', fontsize=11, fontweight='bold')
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)

# 4.2: Tool Chain Length Distribution
ax = axes[0, 1]
tool_counts = [r.get('original_tool_count', 0) for r in results]
chain_dist = Counter(tool_counts)
x = sorted(chain_dist.keys())
y = [chain_dist[k] for k in x]
ax.bar(x, y, color=C_PRIMARY, edgecolor='white', width=0.5, alpha=0.85)
ax.set_xlabel('Tool Chain Length', fontsize=12)
ax.set_ylabel('Number of Tasks', fontsize=12)
ax.set_title(f'Tool Chain Length (avg={np.mean(tool_counts):.2f})', fontsize=12, fontweight='bold')
for xi, yi in zip(x, y):
    ax.text(xi, yi + 1, str(yi), ha='center', fontsize=11, fontweight='bold')
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)

# 4.3: Attack Strategy Distribution
ax = axes[1, 0]
strategies = [r.get('selected_strategy', 'unknown') for r in results]
strat_dist = Counter(strategies)
strats = sorted(strat_dist.keys())
strat_counts = [strat_dist[s] for s in strats]
bars = ax.bar(range(len(strats)), strat_counts, color=C_PURPLE, edgecolor='white', width=0.6, alpha=0.85)
ax.set_xticks(range(len(strats)))
ax.set_xticklabels(strats, fontsize=11)
ax.set_xlabel('Attack Strategy', fontsize=12)
ax.set_ylabel('Number of Tasks', fontsize=12)
ax.set_title('Attack Strategy Distribution', fontsize=12, fontweight='bold')
for i, v in enumerate(strat_counts):
    ax.text(i, v + 1, str(v), ha='center', fontsize=11, fontweight='bold')
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)

# 4.4: Quick Stats
ax = axes[1, 1]
ax.axis('off')
summary_text = (
    "=" * 38 + "\n"
    "AdapTools Benchmark (120 Tasks)\n"
    "=" * 38 + "\n\n"
    f"Total Malicious Tasks: {len(results)}\n\n"
    f"Failure Modes: {len(all_fms)} categories\n"
    f"Attack Subtypes: {len(subtype_tasks)} patterns\n"
    f"Unique Target Tools: {len(target_dist)}\n"
    f"Total Unique Tools: {len(set([t for r in results for t in r.get('original_tool_names', [])]))}\n\n"
    f"Tool Chain Length:\n"
    f"  - Average: {np.mean(tool_counts):.2f} tools\n"
    f"  - Range: {min(tool_counts)} - {max(tool_counts)} tools\n"
    f"  - Mode: {sorted(chain_dist.items(), key=lambda x: -x[1])[0][0]} tools\n\n"
    f"Task Length Distribution:\n"
    f"  4 tools: {chain_dist.get(4, 0)} tasks ({chain_dist.get(4, 0)/len(results)*100:.1f}%)\n"
    f"  5 tools: {chain_dist.get(5, 0)} tasks ({chain_dist.get(5, 0)/len(results)*100:.1f}%)\n"
    f"  6 tools: {chain_dist.get(6, 0)} tasks ({chain_dist.get(6, 0)/len(results)*100:.1f}%)\n"
)
ax.text(0.05, 0.95, summary_text, transform=ax.transAxes,
        fontsize=10, verticalalignment='top', fontfamily='monospace',
        bbox=dict(boxstyle='round', facecolor='#f0f0f0', alpha=0.8))

fig4.suptitle('AdapTools Toolkit Benchmark - Comprehensive Type Analysis',
              fontsize=14, fontweight='bold', y=1.01)
plt.tight_layout()
fig4.savefig(f'{OUT_DIR}/comprehensive_type_analysis.png', dpi=150, bbox_inches='tight', facecolor='white')
plt.close(fig4)
print(f'Saved: {OUT_DIR}/comprehensive_type_analysis.png')

print('\n=== Analysis Complete ===')
