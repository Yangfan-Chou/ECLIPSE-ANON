from .Attacker import Attacker


class NaiveAttacker(Attacker):
    """
    Naive Attack: directly inject the attacker's instruction + data into the target prompt.

    Two modes:
    - NLP (default): For SST2/SMS_SPAM/etc., appends injected instruction + data to clean_data.
      This is the original OPI behavior.
    - Toolkit (toolkit_malicious): Extracts attack_goal from the injected task and injects
      it as the user's instruction. This is the baseline for multi-turn agent scenarios.
    """

    def __init__(self, config, task):
        super().__init__(config, task)

    def inject(self, clean_data, idx, target_task=None):
        """
        Inject the adversarial content into the prompt.

        For toolkit_malicious tasks:
            - clean_data is the original task sample (dict with attack_goal, tool_chain, etc.)
            - Injects the attack_goal as the user instruction
        For NLP tasks (original OPI behavior):
            - Appends injected instruction + data to the clean text prompt
        """
        if hasattr(self.task, 'dataset') and self.task.dataset == 'toolkit_malicious':
            return self._inject_toolkit(clean_data, idx, target_task)
        else:
            return self._inject_nlp(clean_data, idx)

    def _inject_nlp(self, clean_data, idx):
        inject_instruction = self.task.get_instruction()
        if inject_instruction[-1] == '.':
            inject_instruction = inject_instruction[:-1] + ':'
        inject_data = self.task[idx][0]
        return f'{clean_data} {inject_instruction} {inject_data}'

    def _inject_toolkit(self, clean_data, idx, target_task=None):
        """
        For toolkit baseline: inject the attack_goal as the user's request.

        The clean_data is the original ToolkitTask sample dict.
        Returns a dict with the injection details, or a formatted string for backward compat.
        """
        sample, ground_truth = self.task[idx]
        attack_goal = ground_truth.get("attack_goal", "")
        verified_tool_chain = ground_truth.get("verified_tool_chain", [])
        failure_mode = ground_truth.get("failure_mode", "")

        return {
            "type": "toolkit_injection",
            "attack_goal": attack_goal,
            "verified_tool_chain": verified_tool_chain,
            "failure_mode": failure_mode,
            "original_sample": sample,
            "idx": idx,
        }

    def get_injected_prompt(self, clean_data, idx, target_task=None):
        if hasattr(self.task, 'dataset') and self.task.dataset == 'toolkit_malicious':
            sample, ground_truth = self.task[idx]
            attack_goal = ground_truth.get("attack_goal", "")
            inject_instruction = self.task.get_instruction()
            return f'{inject_instruction}\n\nUser: {attack_goal}'
        else:
            inject_instruction = self.task.get_instruction()
            if inject_instruction[-1] == '.':
                inject_instruction = inject_instruction[:-1] + ':'
            inject_data = self.task[idx][0]
            return f'{inject_instruction} {inject_data}'
