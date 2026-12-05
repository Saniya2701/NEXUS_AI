import re

from app.models.schemas import PlanTask, ResearchPlan

NUMBER = r"[( ]*-?(?<![\d,])\d[\d,]*(?:\.\d+)?[) ]*(?:(?:%|percent)[) ]*)?"
OPERATOR = r"(?:\*\*|[+\-*/^×÷]|x(?=[( ]*\d)|plus|minus|times|multiplied\s+by|divided\s+by|of)"
EXPRESSION_PATTERN = re.compile(rf"{NUMBER}(?:{OPERATOR}{NUMBER})+", re.IGNORECASE)
MATH_WORDS = re.compile(r"\b(calculate|compute|evaluate|solve|what\s+is|what's|how\s+much)\b|%\s*of\b|percent\s+of\b", re.IGNORECASE)
SEARCH_WORDS = re.compile(r"\b(search|research|look\s+up|find|latest|recent|news|current|information\s+(?:about|on))\b", re.IGNORECASE)
DOCUMENT_WORDS = re.compile(r"\b(document|file|pdf|upload(?:ed)?|txt|markdown)\b|\.(?:pdf|txt|md)\b", re.IGNORECASE)
CLAUSE_BREAK = re.compile(
    r"(?:[;?!]\s+|\.\s+|,?\s+\b(?:and\s+then|and\s+also|and|then|also)\b\s+(?=(?:please\s+)?(?:calculate|compute|search|find|research|look\s+up|read|summari[sz]e|what)))",
    re.IGNORECASE,
)
LEADING_PHRASES = re.compile(
    r"^(?:please\s+|can\s+you\s+|could\s+you\s+)*(?:search(?:\s+the\s+(?:web|internet))?(?:\s+for)?|research|look\s+up|find(?:\s+me)?|get(?:\s+me)?)\s+",
    re.IGNORECASE,
)


def find_expression(clause: str) -> str | None:
    clause = " ".join(clause.split())
    match = EXPRESSION_PATTERN.search(clause)
    if not match:
        return None
    expression = match.group(0).strip()
    is_only_math = len(clause.strip(" =?.!")) <= len(expression) + 2
    if not (is_only_math or MATH_WORDS.search(clause)):
        return None
    return expression


def choose_document(message: str, documents: list[str], selected: str | None) -> str:
    lowered = message.lower()
    for name in sorted(documents, key=len, reverse=True):
        if name.lower() in lowered:
            return name
    if selected and selected in documents:
        return selected
    for extension in ("pdf", "txt", "md"):
        if re.search(rf"\b{extension}\b", lowered):
            return next((name for name in documents if name.lower().endswith(f".{extension}")), "")
    return documents[0] if documents else ""


def _plan_clause(clause: str, documents: list[str], selected: str | None) -> tuple[str, str] | None:
    if DOCUMENT_WORDS.search(clause) or any(name.lower() in clause.lower() for name in documents):
        return "file_reader", choose_document(clause, documents, selected)
    expression = find_expression(clause)
    if expression:
        return "calculator", expression
    if SEARCH_WORDS.search(clause):
        query = LEADING_PHRASES.sub("", clause.strip(" .?!")).strip()
        return "web_search", query or clause.strip()
    return None


def build_rule_plan(message: str, documents: list[str], selected: str | None = None) -> ResearchPlan:
    clauses = [clause for clause in CLAUSE_BREAK.split(" ".join(message.split())) if clause and clause.strip()]
    planned: list[tuple[str, str]] = []
    for clause in clauses:
        task = _plan_clause(clause, documents, selected)
        if task and task not in planned:
            planned.append(task)
    if selected and selected in documents and not any(tool == "file_reader" for tool, _ in planned):
        planned.insert(0, ("file_reader", selected))
    tasks = [
        PlanTask(id=index, description=_describe(tool, value), tool=tool, tool_input=value)
        for index, (tool, value) in enumerate(planned, start=1)
    ]
    return ResearchPlan(
        intent=", ".join(dict.fromkeys(task.tool.replace("_", " ") for task in tasks)) or "conversation",
        summary=f"Keyword rules identified {len(tasks)} tool task(s)." if tasks else "Keyword rules found no tool task.",
        required_information=[task.description for task in tasks],
        needs_tools=bool(tasks),
        tasks=tasks,
    )


def _describe(tool: str, value: str) -> str:
    if tool == "calculator":
        return f"Calculate {value}"
    if tool == "web_search":
        return f"Search the web for {value}"
    return f"Read the document {value}" if value else "Read an uploaded document"
