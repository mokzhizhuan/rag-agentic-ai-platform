
import ast
import math
import operator

def retrieve_passages(*args, **kwargs):
    # Lazy import keeps calculator-only MCP processes free of Django/LangChain.
    from .performance import measured
    with measured('retriever_import_ms'):
        from ai_frameworks.langchain_rag import retrieve_passages as retrieve
    return retrieve(*args, **kwargs)



def knowledge_search(
    question: str,
    owner_sub: str,
    *,
    document_ids=None,
) -> list[dict]:
    """Retrieve authorized knowledge passages."""

    if not owner_sub:
        raise ValueError("Document owner is required.")

    scope_kwargs = (
        {}
        if document_ids is None
        else {"document_ids": document_ids}
    )

    return retrieve_passages(
        question,
        owner_sub,
        **scope_kwargs,
    )


OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
}

UNARY_OPERATORS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def calculate(expression: str) -> str:
    """Evaluate a restricted arithmetic expression."""

    expression = expression.strip()

    if not expression or len(expression) > 200:
        raise ValueError("Invalid expression length.")

    tree = ast.parse(
        expression,
        mode="eval",
    )

    def evaluate(node, depth=0):

        if depth > 20:
            raise ValueError("Expression is too complex.")

        if isinstance(node, ast.Constant):
            if type(node.value) in (int, float):
                result = node.value
            else:
                raise ValueError("Unsupported value.")

        elif isinstance(node, ast.BinOp):
            operation = OPERATORS.get(type(node.op))

            if operation is None:
                raise ValueError("Unsupported operator.")

            result = operation(
                evaluate(node.left, depth + 1),
                evaluate(node.right, depth + 1),
            )

        elif isinstance(node, ast.UnaryOp):
            operation = UNARY_OPERATORS.get(type(node.op))

            if operation is None:
                raise ValueError("Unsupported operator.")

            result = operation(
                evaluate(node.operand, depth + 1)
            )

        else:
            raise ValueError("Unsupported expression.")

        if abs(result) > 10**15 or not math.isfinite(result):
            raise ValueError("Result exceeds allowed limits.")

        return result

    return str(evaluate(tree.body))
