"""Four arithmetic operations, without expression evaluation."""

import json
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, FiniteFloat

from agent_runtime.tools.schemas import RegisteredTool, ToolDefinition


class CalculatorArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    operation: Literal["add", "subtract", "multiply", "divide"]
    a: FiniteFloat
    b: FiniteFloat


async def calculate(arguments: dict[str, object]) -> str:
    args = CalculatorArguments.model_validate(arguments)
    match args.operation:
        case "add":
            result = args.a + args.b
        case "subtract":
            result = args.a - args.b
        case "multiply":
            result = args.a * args.b
        case "divide":
            result = args.a / args.b
    if not math.isfinite(result):
        raise ValueError("Result must be finite")
    return json.dumps({"result": result}, allow_nan=False)


def calculator_tool() -> RegisteredTool:
    return RegisteredTool(
        ToolDefinition(
            name="calculator",
            description="Calculate add, subtract, multiply or divide on a and b.",
            parameters=CalculatorArguments.model_json_schema(),
        ),
        calculate,
        arguments_model=CalculatorArguments,
    )
