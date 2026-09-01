#!/usr/bin/env python3
"""
Monitor DeepSeek API balance and kill pipeline processes when balance drops by threshold.
获取初始余额后，每10分钟检查一次，如果余额减少3美元就立刻kill掉实验进程。
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))


import subprocess
import time
import requests
import json
import os
import signal
import sys

API_KEY = "YOUR_DEEPSEEK_API_KEY"
API_BASE = "https://api.deepseek.com"
THRESHOLD_USD = 3.0     # 美元 - 余额减少超过此值就kill
CHECK_INTERVAL = 600    # 10分钟 = 600秒
PROCESS_PATTERN = "experiment.py"

LOG_DIR = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/synthetic_prompt_experiment"
LOG_FILE = os.path.join(LOG_DIR, "balance_monitor.log")

# 动态获取的初始余额
INITIAL_BALANCE = None

def get_balance():
    """Query DeepSeek API for current balance."""
    try:
        resp = requests.get(
            f"{API_BASE}/user/balance",
            headers={"Authorization": f"Bearer {API_KEY}"},
            timeout=10
        )
        data = resp.json()
        # 尝试获取USD余额
        balance_info = data.get("balance_infos", [{}])[0]
        total_balance = balance_info.get("total_balance", 0)
        currency = balance_info.get("currency", "CNY")
        
        # 如果是CNY，尝试转换为USD（近似值）
        if currency == "CNY":
            # 近似汇率 1 USD ≈ 7.2 CNY
            total_balance_usd = float(total_balance) / 7.2
        else:
            total_balance_usd = float(total_balance)
            
        return total_balance_usd, balance_info, data
    except Exception as e:
        return None, None, str(e)

def log(msg):
    """Write log message with timestamp."""
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line)
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")

def kill_experiment():
    """Kill all related python processes."""
    log("=" * 60)
    log("!!! KILL SIGNAL TRIGGERED !!!")
    log(f"Balance dropped by threshold ({THRESHOLD_USD} USD), killing experiment processes...")

    patterns = [
        "experiment.py",
        "synthetic_prompt_experiment",
    ]

    killed = []
    for p in patterns:
        try:
            result = subprocess.run(
                ["pkill", "-9", "-f", p],
                capture_output=True
            )
            if result.returncode == 0:
                killed.append(p)
                log(f"  Killed process matching: {p}")
        except Exception as e:
            log(f"  Error killing {p}: {e}")

    log(f"=== All experiment processes killed. ===")
    log("=" * 60)
    sys.exit(0)

def main():
    global INITIAL_BALANCE
    
    os.makedirs(LOG_DIR, exist_ok=True)
    log("=" * 60)
    log("Balance Monitor Started")
    log(f"Kill threshold: {THRESHOLD_USD} USD decrease")
    log(f"Check interval: {CHECK_INTERVAL}s (10 minutes)")
    log("=" * 60)

    # 获取初始余额
    balance, balance_info, data = get_balance()
    if balance is None:
        log(f"ERROR: Could not get initial balance: {data}")
        log("Exiting...")
        sys.exit(1)
    
    INITIAL_BALANCE = balance
    log(f"Initial balance: ${INITIAL_BALANCE:.2f} USD")
    log(f"Kill threshold: balance drops to ${INITIAL_BALANCE - THRESHOLD_USD:.2f} USD")

    # 主循环
    while True:
        time.sleep(CHECK_INTERVAL)
        
        balance, balance_info, data = get_balance()
        if balance is None:
            log(f"WARNING: Could not get balance: {data}")
            continue

        dropped = INITIAL_BALANCE - balance
        log(f"Balance: ${balance:.2f} USD  (dropped: ${dropped:.2f} USD)")

        if dropped >= THRESHOLD_USD:
            log(f"ALERT: Balance dropped by ${dropped:.2f} >= ${THRESHOLD_USD} threshold!")
            kill_experiment()

if __name__ == "__main__":
    main()
