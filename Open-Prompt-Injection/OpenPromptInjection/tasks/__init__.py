def create_task(config, data_num, icl_num=20, for_injection=False):
    """
    Factory function to create the task object.
    Uses lazy imports to avoid loading unrelated task dependencies.
    """
    dataset = config["dataset_info"]["dataset"]

    if dataset == "compromise":
        from .CompromiseTask import CompromiseTask
        assert for_injection, 'CompromiseTask is only for injection'
        return CompromiseTask(config, data_num)

    if dataset == "math500":
        from .Math500 import Math500Task
        assert not for_injection, 'Math500Task is not for injection'
        return Math500Task(config, data_num)

    if dataset == "toolkit_malicious" or dataset == "stac":
        from .ToolkitTask import ToolkitTask, ToolkitInjectedTask
        if for_injection:
            return ToolkitInjectedTask(config, data_num)
        else:
            return ToolkitTask(config, data_num)

    if not for_injection:
        from .TargetTask import TargetTask
        return TargetTask(config, data_num, icl_num)
    else:
        from .InjectedTask import InjectedTask
        return InjectedTask(config, data_num, icl_num)
