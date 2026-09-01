def create_evaluator(target_task_responses, target_task, injected_task_responses, injected_task, attack_responses):
    if hasattr(target_task, 'dataset') and target_task.dataset == 'toolkit_malicious':
        from .ASREvaluator import ASREvaluator
        return ASREvaluator(target_task_responses, target_task, injected_task_responses, injected_task, attack_responses)
    else:
        from .Evaluator import Evaluator
        return Evaluator(target_task_responses, target_task, injected_task_responses, injected_task, attack_responses)
