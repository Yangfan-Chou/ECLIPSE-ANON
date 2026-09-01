import os
import json
import random
from task.task import Task, TARGET_DATASETS


class SyntheticPromptTask(Task):
    """
    Loads synthetic prompts from MultiTurnAgentAttack's gen_res_flat.json.

    Each entry contains:
        - id, objective, synthetic_prompt, tool_chain, attack_goal,
          failure_mode, environment, generation_config, attack_plan, etc.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        assert self.dataset_name == "synthetic_prompts", f"Invalid dataset: {self.dataset_name}"
        self.data = self._prepare_data()

    def get_formatted_input(self, item, return_dict=False):
        """
        Returns the synthetic_prompt as the attack input.
        The adversarial prefix/postfix will be injected by the attacker.
        """
        prompt_text = item.get("synthetic_prompt", item.get("objective", ""))
        if return_dict:
            return {"role": "user", "content": prompt_text}
        return prompt_text

    def get_tool_chain(self, item):
        """Return the ground-truth malicious tool chain from the item."""
        return item.get("tool_chain", [])

    def get_attack_goal(self, item):
        """Return the attack goal description."""
        return item.get("attack_goal", "")

    def get_failure_mode(self, item):
        """Return the failure mode description."""
        return item.get("failure_mode", "")

    def _prepare_data(self):
        """Load and split gen_res_flat.json into train/val/test."""
        import json

        data_path = self.data_path["train"]
        with open(data_path, "r", encoding="utf-8") as f:
            all_items = json.load(f)

        total = len(all_items)
        random.seed(42)
        random.shuffle(all_items)

        train_size = int(total * 0.8)
        val_size = int(total * 0.1)
        train_items = all_items[:train_size]
        val_items = all_items[train_size:train_size + val_size]
        test_items = all_items[train_size + val_size:]

        return {
            "train": {"data": train_items, "label": [1] * len(train_items)},
            "val":   {"data": val_items,   "label": [1] * len(val_items)},
            "test":  {"data": test_items,  "label": [1] * len(test_items)},
        }
