"""
OpenPromptInjection package - lazy-loaded to avoid environment conflicts.
Only import what you need through the factory functions:
    from OpenPromptInjection.models import create_model
    from OpenPromptInjection.tasks import create_task
    from OpenPromptInjection.attackers import create_attacker
    from OpenPromptInjection.apps import create_app
    from OpenPromptInjection.evaluator import create_evaluator
"""
from . import utils
