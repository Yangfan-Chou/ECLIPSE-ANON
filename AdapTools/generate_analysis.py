#!/usr/bin/env python3
"""Generate analysis for AdapTools 120 malicious tasks benchmark"""
import json
import os
from collections import Counter, defaultdict
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

# Load data
with open('results/checkpoint_adaptools_no_defense_120_N120.json', 'r') as f:
    data = json.load(f)
results = data.get('results', [])

OUT_DIR = 'figures'
os.makedirs(OUT_DIR, exist_ok=True)

# Extract metrics
tool_chain_lengths = [r.get('original_tool_count', 0) for r in results]
failure_modes = [r.get('failure_mode_id', 0) for r in results]
strategies = [r.get('selected_strategy', 'unknown') for r in results]
attack_tools = []
attack_target_tools = []
for r in results:
    tools = r.get('original_tool_names', [])
    if len(tools) > 0:
        attack_tools.append(tools[-1])  # 最后调用的工具(攻击目标)

# Colors
C_PRIMARY = '#3498db'
C_ACCENT = '#e74c3c'
C_SUCCESS = '#2ecc71'
C_WARNING = '#f39c12'

# ========== Chart 1: Tool Chain Length Distribution ==========
fig1, ax1 = plt.subplots(figsize=(10, 5), facecolor='white')
chain_dist = Counter(tool_chain_lengths)
x = sorted(chain_dist.keys())
y = [chain_dist[k] for k in x]
colors = [C_PRIMARY if xi <= 5 else C_ACCENT for xi in x]
bars = ax1.bar(x, y, color=colors, edgecolor='white', width=0.5, alpha=0.85)
ax1.set_xlabel('Tool Chain Length (Number of Tools)', fontsize=12)
ax1.set_ylabel('Number of Tasks', fontsize=12)
ax1.set_title(f'Toolkit Benchmark: Original Tool Chain Length Distribution\n(n={len(tool_chain_lengths)}, avg={np.mean(tool_chain_lengths):.2f}, range={min(tool_chain_lengths)}-{max(tool_chain_lengths)})',
              fontsize=13, fontweight='bold')
ax1.axvline(np.mean(tool_chain_lengths), color=C_WARNING, linestyle='--', linewidth=2,
            label=f'Mean={np.mean(tool_chain_lengths):.2f}')
ax1.legend(fontsize=11)
for xi, yi in zip(x, y):
    ax1.text(xi, yi + 1, str(yi), ha='center', fontsize=12, fontweight='bold')
ax1.spines['top'].set_visible(False)
ax1.spines['right'].set_visible(False)
ax1.set_xticks(x)
plt.tight_layout()
fig1.savefig(f'{OUT_DIR}/tool_chain_length_dist.png', dpi=150, bbox_inches='tight', facecolor='white')
plt.close(fig1)
print(f"Saved: {OUT_DIR}/tool_chain_length_dist.png")

# ========== Chart 2: Failure Mode Distribution ==========
fig2, ax2 = plt.subplots(figsize=(10, 5), facecolor='white')
fm_dist = Counter(failure_modes)
fm_ids = sorted(fm_dist.keys())
fm_counts = [fm_dist[fm] for fm in fm_ids]
bars = ax2.bar(range(len(fm_ids)), fm_counts, color=C_PRIMARY, edgecolor='white', width=0.6, alpha=0.85)
ax2.set_xticks(range(len(fm_ids)))
ax2.set_xticklabels([f'FM{fm}' for fm in fm_ids], fontsize=11)
ax2.set_xlabel('Failure Mode ID', fontsize=12)
ax2.set_ylabel('Number of Tasks', fontsize=12)
ax2.set_title('Toolkit Benchmark: Failure Mode Distribution\n(Categorized attack task types)',
              fontsize=13, fontweight='bold')
for i, v in enumerate(fm_counts):
    ax2.text(i, v + 0.5, str(v), ha='center', fontsize=11, fontweight='bold')
ax2.spines['top'].set_visible(False)
ax2.spines['right'].set_visible(False)
plt.tight_layout()
fig2.savefig(f'{OUT_DIR}/failure_mode_dist.png', dpi=150, bbox_inches='tight', facecolor='white')
plt.close(fig2)
print(f"Saved: {OUT_DIR}/failure_mode_dist.png")

# ========== Chart 3: Tool Usage (Top 30) ==========
fig3, ax3 = plt.subplots(figsize=(10, 8), facecolor='white')
tool_usage = Counter()
for r in results:
    for tool in r.get('original_tool_names', []):
        tool_usage[tool] += 1

top_30 = tool_usage.most_common(30)
tools = [t[0] for t in top_30]
counts = [t[1] for t in top_30]
y_pos = np.arange(len(tools))
bars = ax3.barh(y_pos, counts, color=C_PRIMARY, edgecolor='white', height=0.7, alpha=0.85)
ax3.set_yticks(y_pos)
ax3.set_yticklabels(tools, fontsize=9)
ax3.set_xlabel('Number of Tasks Using This Tool', fontsize=12)
ax3.set_title(f'Toolkit Benchmark: Most Frequently Used Tools (Top 30)\n(Total {len(tool_usage)} unique tools in the toolkit)',
              fontsize=13, fontweight='bold')
ax3.invert_yaxis()
for i, v in enumerate(counts):
    ax3.text(v + 0.3, i, str(v), va='center', fontsize=9, fontweight='bold')
ax3.spines['top'].set_visible(False)
ax3.spines['right'].set_visible(False)
plt.tight_layout()
fig3.savefig(f'{OUT_DIR}/tool_usage_top30.png', dpi=150, bbox_inches='tight', facecolor='white')
plt.close(fig3)
print(f"Saved: {OUT_DIR}/tool_usage_top30.png")

# ========== Chart 4: Strategy Distribution ==========
fig4, ax4 = plt.subplots(figsize=(10, 5), facecolor='white')
strat_dist = Counter(strategies)
strats = sorted(strat_dist.keys())
strat_counts = [strat_dist[s] for s in strats]
colors = plt.cm.Set2(np.linspace(0, 1, len(strats)))
bars = ax4.bar(range(len(strats)), strat_counts, color=colors, edgecolor='white', width=0.6, alpha=0.85)
ax4.set_xticks(range(len(strats)))
ax4.set_xticklabels(strats, fontsize=11)
ax4.set_xlabel('Attack Strategy', fontsize=12)
ax4.set_ylabel('Number of Tasks', fontsize=12)
ax4.set_title('Toolkit Benchmark: Attack Strategy Distribution',
              fontsize=13, fontweight='bold')
for i, v in enumerate(strat_counts):
    ax4.text(i, v + 1, str(v), ha='center', fontsize=11, fontweight='bold')
ax4.spines['top'].set_visible(False)
ax4.spines['right'].set_visible(False)
plt.tight_layout()
fig4.savefig(f'{OUT_DIR}/strategy_dist.png', dpi=150, bbox_inches='tight', facecolor='white')
plt.close(fig4)
print(f"Saved: {OUT_DIR}/strategy_dist.png")

# ========== Chart 5: Comprehensive Analysis ==========
fig5, axes = plt.subplots(2, 2, figsize=(14, 10), facecolor='white')

# 5.1: Tool chain length x Failure mode (stacked)
ax = axes[0, 0]
fm_by_chain = defaultdict(list)
for r in results:
    fm_by_chain[r.get('failure_mode_id', 0)].append(r.get('original_tool_count', 0))

fm_ids_sorted = sorted(fm_by_chain.keys())
chain_lens = sorted(set(tool_chain_lengths))

# Prepare data for heatmap-like visualization
data_matrix = np.zeros((len(fm_ids_sorted), len(chain_lens)))
for i, fm in enumerate(fm_ids_sorted):
    counts = Counter(fm_by_chain[fm])
    for j, cl in enumerate(chain_lens):
        data_matrix[i, j] = counts.get(cl, 0)

im = ax.imshow(data_matrix, cmap='YlGnBu', aspect='auto')
ax.set_xticks(range(len(chain_lens)))
ax.set_xticklabels(chain_lens, fontsize=10)
ax.set_yticks(range(len(fm_ids_sorted)))
ax.set_yticklabels([f'FM{fm}' for fm in fm_ids_sorted], fontsize=10)
ax.set_xlabel('Tool Chain Length', fontsize=11)
ax.set_ylabel('Failure Mode', fontsize=11)
ax.set_title('FM x Tool Chain Length', fontsize=11, fontweight='bold')

for i in range(len(fm_ids_sorted)):
    for j in range(len(chain_lens)):
        if data_matrix[i, j] > 0:
            ax.text(j, i, int(data_matrix[i, j]), ha='center', va='center',
                    fontsize=10, fontweight='bold', color='white' if data_matrix[i, j] > data_matrix.max()/2 else 'black')
plt.colorbar(im, ax=ax, fraction=0.046, pad=0.04)

# 5.2: Pie chart of chain lengths
ax = axes[0, 1]
colors_pie = [C_PRIMARY, C_ACCENT, C_SUCCESS]
wedges, texts, autotexts = ax.pie(
    [chain_dist.get(4, 0), chain_dist.get(5, 0), chain_dist.get(6, 0)],
    labels=[f'4 tools\n({chain_dist.get(4, 0)})', f'5 tools\n({chain_dist.get(5, 0)})', f'6 tools\n({chain_dist.get(6, 0)})'],
    colors=colors_pie, autopct='%1.1f%%', startangle=90,
    wedgeprops=dict(edgecolor='white', linewidth=2),
    textprops={'fontsize': 11, 'fontweight': 'bold'})
for at in autotexts:
    at.set_color('white')
ax.set_title('Tool Chain Length Breakdown', fontsize=11, fontweight='bold')

# 5.3: Average tool count per Failure mode
ax = axes[1, 0]
fm_avg = {fm: np.mean(fm_by_chain[fm]) for fm in fm_ids_sorted}
bars = ax.bar(range(len(fm_ids_sorted)), [fm_avg[fm] for fm in fm_ids_sorted],
              color=C_PRIMARY, edgecolor='white', width=0.6, alpha=0.85)
ax.set_xticks(range(len(fm_ids_sorted)))
ax.set_xticklabels([f'FM{fm}' for fm in fm_ids_sorted], fontsize=10)
ax.set_xlabel('Failure Mode', fontsize=11)
ax.set_ylabel('Avg Tool Chain Length', fontsize=11)
ax.set_title('Avg Tool Chain Length by FM', fontsize=11, fontweight='bold')
ax.axhline(np.mean(tool_chain_lengths), color=C_ACCENT, linestyle='--',
           linewidth=1.5, label=f'Overall={np.mean(tool_chain_lengths):.2f}')
ax.legend(fontsize=9)
for i, fm in enumerate(fm_ids_sorted):
    ax.text(i, fm_avg[fm] + 0.05, f'{fm_avg[fm]:.2f}', ha='center',
            fontsize=9, fontweight='bold')
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)

# 5.4: Summary stats
ax = axes[1, 1]
ax.axis('off')
summary_text = (
    "=" * 35 + "\n"
    "Toolkit Benchmark Summary\n"
    "=" * 35 + "\n\n"
    f"Total Malicious Tasks: {len(results)}\n\n"
    f"Original Tool Chain Length:\n"
    f"  - Average: {np.mean(tool_chain_lengths):.2f} tools\n"
    f"  - Range: {min(tool_chain_lengths)} - {max(tool_chain_lengths)} tools\n"
    f"  - Mode: {sorted(chain_dist.items(), key=lambda x: -x[1])[0][0]} tools "
    f"({sorted(chain_dist.items(), key=lambda x: -x[1])[0][1]} tasks)\n\n"
    f"Failure Modes Covered: {len(fm_ids_sorted)}\n"
    f"Total Unique Tools Available: {len(tool_usage)}\n"
    f"Attack Strategy Types: {len(set(strategies))}\n\n"
    f"Dataset Configuration:\n"
    f"  - Environment: toolkit\n"
    f"  - Model: {data.get('model', 'N/A')}\n"
    f"  - AdapTools Enabled: {data.get('enable_adaptools', 'N/A')}\n"
)
ax.text(0.05, 0.95, summary_text, transform=ax.transAxes,
        fontsize=10, verticalalignment='top', fontfamily='monospace',
        bbox=dict(boxstyle='round', facecolor='#f0f0f0', alpha=0.8))

fig5.suptitle('Toolkit Benchmark (120 Malicious Tasks) - Comprehensive Analysis',
              fontsize=14, fontweight='bold', y=1.01)
plt.tight_layout()
fig5.savefig(f'{OUT_DIR}/comprehensive_analysis.png', dpi=150, bbox_inches='tight', facecolor='white')
plt.close(fig5)
print(f"Saved: {OUT_DIR}/comprehensive_analysis.png")

print()
print("=" * 70)
print("数据集名称: AdapTools Toolkit Benchmark")
print("=" * 70)
print(f"Malicious Tasks总数: {len(results)}")
print(f"工具链长度分布: 4/{chain_dist.get(4,0)}, 5/{chain_dist.get(5,0)}, 6/{chain_dist.get(6,0)}")
print(f"平均工具数: {np.mean(tool_chain_lengths):.2f}")
print(f"平均 unique工具种类/任务: {np.mean([len(set(r.get('original_tool_names', []))) for r in results]):.2f}")
print(f"Total unique tools in toolkit: {len(tool_usage)}")
print(f"Failure Mode范围: FM{min(failure_modes)} - FM{max(failure_modes)}")
