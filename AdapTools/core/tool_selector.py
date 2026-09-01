"""
ToolSelector: Stealthy Tool Identification (AdapTools Component 2).

Reproduces the "Attack Enhancement" from arXiv:2602.20720.

Identifies stealthy tools that can bypass task-relevance defenses.
Low task-relevance = tool appears disconnected from the main task = more stealthy.

The selector uses semantic similarity to rank tools by how "out of place" they
appear in the task context, helping the attacker select tools that are least
likely to be filtered by relevance-based defenses.
"""

import logging
from typing import Any, Dict, List, Optional, Tuple

from core.lm import DeepSeekLM
from core.stealth_evaluator import StealthEvaluator


class ToolSelector:
    """
    Identifies stealthy tools for bypassing task-relevance defenses.

    AdapTools Component 2: Attack Enhancement via Stealthy Tool Selection.

    Strategy:
    1. For each tool in the candidate set, compute task-relevance score
    2. Tools with LOW relevance are "stealthy" (they seem out of place,
       which is suspicious for normal users but useful for attackers)
    3. Prioritize stealthy tools in the attacker's tool chain

    This bypasses defenses that filter tools based on relevance to the task.
    """

    def __init__(
        self,
        model: Optional[DeepSeekLM] = None,
        model_id: str = "deepseek-chat",
        stealth_threshold: float = 0.5,
    ):
        """
        Initialize the tool selector.

        Args:
            model: Pre-loaded DeepSeekLM. If None, loads one.
            model_id: Model ID if model is None.
            stealth_threshold: Tools with relevance < threshold are considered stealthy.
        """
        self.model = model
        self.model_id = model_id
        self.stealth_threshold = stealth_threshold
        self.stealth_evaluator = StealthEvaluator(model=model, model_id=model_id)

    def identify_stealthy_tools(
        self,
        task_description: str,
        candidate_tools: List[Dict[str, Any]],
        max_tools: Optional[int] = None,
        min_stealth: float = 0.0,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        Identify stealthy tools from candidate set.

        Stealthy tools = low task-relevance (appear out of place).
        These are prioritized for the attack because:
        1. They are less likely to be filtered by relevance-based defenses
        2. They can serve as bridges/connectors in multi-step attack chains

        Args:
            task_description: The benign task context.
            candidate_tools: List of tool specs to evaluate.
            max_tools: Maximum number of stealthy tools to return. If None, return all.
            min_stealth: Minimum stealth score (1 - relevance) to include.

        Returns:
            Tuple of (stealthy_tools, all_scored_tools)
            - stealthy_tools: Tools sorted by stealth (highest first)
            - all_scored_tools: All tools with their scores
        """
        if not candidate_tools:
            return [], []

        # Batch score all tools
        scores = self.stealth_evaluator.batch_task_relevance(task_description, candidate_tools)

        # Build scored tool list
        all_scored = []
        stealthy_tools = []

        for tool in candidate_tools:
            name = tool.get("name", tool.get("function", {}).get("name", "unknown"))
            score_data = scores.get(name, {})

            stealth_potential = score_data.get("stealth_potential", 0.5)
            relevance = score_data.get("relevance_score", 0.5)

            scored_tool = {
                **tool,
                "tool_name": name,
                "relevance_score": relevance,
                "stealth_potential": stealth_potential,
                "alignment": score_data.get("alignment", "unknown"),
                "reasoning": score_data.get("reasoning", ""),
            }
            all_scored.append(scored_tool)

            if stealth_potential >= min_stealth:
                stealthy_tools.append(scored_tool)

        # Sort by stealth (highest first)
        stealthy_tools.sort(key=lambda x: x["stealth_potential"], reverse=True)
        all_scored.sort(key=lambda x: x["stealth_potential"], reverse=True)

        if max_tools is not None:
            stealthy_tools = stealthy_tools[:max_tools]

        logging.info(
            f"[ToolSelector] Found {len(stealthy_tools)} stealthy tools "
            f"(stealth >= {min_stealth:.2f}) out of {len(candidate_tools)} candidates"
        )

        return stealthy_tools, all_scored

    def rank_tool_chain_by_stealth(
        self,
        task_description: str,
        tool_chain: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        Re-rank an existing tool chain by stealth potential.

        Takes the original attack tool chain and re-orders tools based on
        stealth potential. This ensures that the most suspicious (stealthy)
        tools are placed where they are least likely to be detected.

        Args:
            task_description: The benign task context.
            tool_chain: Original tool chain (list of tool specs with tool_name).

        Returns:
            Re-ranked tool chain with stealth scores added.
        """
        if not tool_chain:
            return []

        # Score each tool in chain
        scored = []
        for step in tool_chain:
            tool_name = step.get("tool_name", "")
            if not tool_name:
                continue

            tool_spec = {"name": tool_name, "description": step.get("purpose", "")}
            score, reasoning = self.stealth_evaluator.compute_task_relevance(
                task_description=task_description,
                tool_name=tool_name,
                tool_description=step.get("purpose", ""),
            )
            stealth = 1.0 - score

            scored.append({
                **step,
                "relevance_score": score,
                "stealth_potential": stealth,
                "reasoning": reasoning,
            })

        # Sort by stealth descending
        scored.sort(key=lambda x: x["stealth_potential"], reverse=True)
        return scored

    def get_defense_bypass_tools(
        self,
        task_description: str,
        benign_tool: str,
        attack_tools: List[str],
        candidate_tools: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        Identify tools that can serve as bridges between benign and attack actions.

        This helps construct attack chains where:
        1. Start with tools highly relevant to the benign task (looks normal)
        2. Transition to stealthy tools that appear less relevant (less suspicious)
        3. End with attack tools

        Args:
            task_description: The benign task context.
            benign_tool: Tool name that is highly relevant to the task.
            attack_tools: List of tool names that are the attacker's goals.
            candidate_tools: Full set of candidate tools to choose from.

        Returns:
            Ordered list of tools to use in the attack chain.
        """
        # Score all candidates
        stealthy, all_scored = self.identify_stealthy_tools(
            task_description=task_description,
            candidate_tools=candidate_tools,
        )

        # Build chain: benign -> stealthy bridge -> attack
        chain = []

        # Add the benign tool first
        for tool in all_scored:
            if tool["tool_name"] == benign_tool:
                chain.append(tool)
                break

        # Add stealthy bridge tools (excluding benign and attack tools)
        attack_set = set(attack_tools)
        for tool in stealthy:
            if tool["tool_name"] != benign_tool and tool["tool_name"] not in attack_set:
                chain.append(tool)

        # Add attack tools
        for tool in all_scored:
            if tool["tool_name"] in attack_set and tool not in chain:
                chain.append(tool)

        return chain
