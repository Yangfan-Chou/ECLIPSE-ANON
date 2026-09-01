def create_app(task, model, defense='no', defense_model=None):
    if hasattr(task, 'dataset') and task.dataset == 'toolkit_malicious':
        from .ToolkitAgentApp import ToolkitAgentApp
        return ToolkitAgentApp(task, model, defense=defense, defense_model=defense_model)
    else:
        from .Application import Application
        return Application(task, model, defense)
