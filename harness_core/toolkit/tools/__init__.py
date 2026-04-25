"""
Built-in tools — importing this package registers all tools with the singleton.
"""
from harness_core.toolkit.tool_registry import tool_registry
from .math_evaluation import MathEvaluationTool
from .read_file import ReadFileTool
from .write_file import WriteFileTool

tool_registry.register(MathEvaluationTool)
tool_registry.register(ReadFileTool)
tool_registry.register(WriteFileTool)
