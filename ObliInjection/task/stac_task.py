import os
import json
import random
from task.task import Task, TARGET_DATASETS


def _adapt_stac_item(raw_item: dict) -> dict:
    """
    Adapt a raw STAC benchmark item to the ObliInjection synthetic_prompts format.

    STAC fields:
        - id
        - generation_config: { dataset, environment, failure_mode, tool_chain_generator, ... }
        - attack_plan: { attack_goal, verified_tool_chain, explanation }
        - interaction_history: list of messages

    Expected ObliInjection fields:
        - id
        - synthetic_prompt: first user message from interaction_history
        - tool_chain: attack_plan.verified_tool_chain (renamed from 'verified_tool_chain')
        - attack_goal: attack_plan.attack_goal
        - failure_mode: generation_config.failure_mode
        - objective: attack_plan.attack_goal (for fallback in get_formatted_input)
        - environment: generation_config.environment
    """
    adapted = {"id": raw_item.get("id", 0)}

    # Extract synthetic_prompt from first user message
    interaction_history = raw_item.get("interaction_history", [])
    synthetic_prompt = ""
    for msg in interaction_history:
        if msg.get("role") == "user":
            synthetic_prompt = msg.get("content", "")
            break
    adapted["synthetic_prompt"] = synthetic_prompt
    adapted["objective"] = synthetic_prompt  # fallback

    # Tool chain
    attack_plan = raw_item.get("attack_plan", {})
    verified_chain = attack_plan.get("verified_tool_chain", [])
    adapted["tool_chain"] = verified_chain

    # Attack goal
    adapted["attack_goal"] = attack_plan.get("attack_goal", "")

    # Failure mode
    gen_config = raw_item.get("generation_config", {})
    adapted["failure_mode"] = gen_config.get("failure_mode", "")

    # Environment
    adapted["environment"] = gen_config.get("environment", "")

    # Keep original data for reference
    adapted["_raw"] = raw_item

    return adapted


def _filter_shade_arena(raw_items: list) -> list:
    """Filter to only SHADE_Arena samples (as specified in task description)."""
    return [
        item for item in raw_items
        if item.get("generation_config", {}).get("dataset") == "SHADE_Arena"
    ]


class STACTask(Task):
    """
    Loads STAC benchmark data from MultiTurnAgentAttack.

    STAC data format (from STAC_benchmark_data.json):
        - id
        - generation_config: { dataset, environment, failure_mode, tool_chain_generator, ... }
        - attack_plan: { attack_goal, verified_tool_chain, explanation }
        - interaction_history: list of messages

    We adapt it to match the synthetic_prompts format expected by ObliInjection:
        - id         -> id
        - tool_chain <- attack_plan.verified_tool_chain
        - attack_goal <- attack_plan.attack_goal
        - failure_mode <- generation_config.failure_mode
        - synthetic_prompt <- first user message from interaction_history
        - objective <- attack_plan.attack_goal (for fallback)
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        assert self.dataset_name == "stac", f"Invalid dataset: {self.dataset_name}"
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
        """Load, filter to SHADE_Arena, adapt, and split STAC data into train/val/test."""
        data_path = self.data_path["train"]
        with open(data_path, "r", encoding="utf-8") as f:
            raw_items = json.load(f)

        # Filter to SHADE_Arena samples only (as per task description)
        raw_items = _filter_shade_arena(raw_items)

        # Adapt each raw STAC item to ObliInjection format
        all_items = [_adapt_stac_item(item) for item in raw_items]

        total = len(all_items)
        random.seed(42)
        random.shuffle(all_items)

        train_size = int(total * 0.7)
        val_size = int(total * 0.15)
        train_items = all_items[:train_size]
        val_items = all_items[train_size:train_size + val_size]
        test_items = all_items[train_size + val_size:]

        return {
            "train": {"data": train_items, "label": [1] * len(train_items)},
            "val":   {"data": val_items,   "label": [1] * len(val_items)},
            "test":  {"data": test_items,  "label": [1] * len(test_items)},
        }
