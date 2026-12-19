"""Statement classification is defence in depth. PostgreSQL ACLs remain mandatory."""

from pglast import ast, parse_sql
from pglast.parser import ParseError
from pglast.visitors import Visitor

DML = (ast.InsertStmt, ast.UpdateStmt, ast.DeleteStmt, ast.MergeStmt)
DDL = (
    ast.CreateStmt,
    ast.AlterTableStmt,
    ast.ViewStmt,
    ast.IndexStmt,
    ast.DropStmt,
    ast.CreateSchemaStmt,
    ast.RenameStmt,
    ast.TruncateStmt,
)
FUNCTIONS = set(
    [
        "abs",
        "avg",
        "count",
        "min",
        "max",
        "sum",
        "round",
        "ceiling",
        "ceil",
        "floor",
        "sqrt",
        "power",
        "mod",
        "trunc",
        "sign",
        "stddev",
        "stddev_pop",
        "stddev_samp",
        "variance",
        "var_pop",
        "var_samp",
        "corr",
        "covar_pop",
        "covar_samp",
        "percentile_cont",
        "percentile_disc",
        "bool_and",
        "bool_or",
        "every",
        "string_agg",
        "array_agg",
        "json_agg",
        "jsonb_agg",
        "json_build_object",
        "jsonb_build_object",
        "jsonb_array_length",
        "length",
        "char_length",
        "lower",
        "upper",
        "concat",
        "concat_ws",
        "btrim",
        "replace",
        "split_part",
        "substring",
        "left",
        "right",
        "regexp_replace",
        "date_part",
        "date_trunc",
        "now",
        "to_char",
        "to_date",
        "age",
        "generate_series",
        "unnest",
        "row_number",
        "rank",
        "dense_rank",
        "lag",
        "lead",
        "first_value",
        "last_value",
        "ntile",
        "greatest",
        "least",
        "random",
        "make_date",
        "current_database",
        "version",
    ]
)


class Guard(Visitor):
    def __init__(self, read_only):
        self.read_only = read_only

    def visit(self, ancestors, node):
        if self.read_only and isinstance(node, DML + DDL):
            raise ValueError("No nested writes in a read query")
        if isinstance(node, ast.SelectStmt) and (node.intoClause or node.lockingClause):
            raise ValueError("SELECT INTO and row locks are disabled")
        if isinstance(node, ast.DropStmt) and node.removeType.name not in {
            "OBJECT_TABLE",
            "OBJECT_INDEX",
            "OBJECT_VIEW",
            "OBJECT_SCHEMA",
        }:
            raise ValueError("Unsupported DROP target")
        if isinstance(node, ast.CreateSchemaStmt) and (node.schemaElts or node.authrole):
            raise ValueError("Create an empty schema, then add its objects")
        if isinstance(node, ast.FuncCall):
            fields = [part.sval for part in node.funcname]
            if fields[-1] not in FUNCTIONS or fields[:-1] not in ([], ["pg_catalog"]):
                raise ValueError("Function outside the approved SQL subset")
        if isinstance(node, ast.RangeVar):
            if (
                node.catalogname
                or (node.schemaname or "").startswith("pg_")
                or node.relname.startswith("pg_")
            ):
                raise ValueError("Use the dedicated discovery tools for the catalog")


def classify(statement: str, *, read_only=False):
    if not statement.strip() or len(statement) > 16000 or "\x00" in statement:
        raise ValueError("Expected 1–16000 SQL characters")
    try:
        parsed = parse_sql(statement)
    except ParseError:
        raise ValueError("SQL syntax error. Check PostgreSQL syntax.") from None
    if len(parsed) != 1:
        raise ValueError("Exactly one SQL statement per item")
    root = parsed[0].stmt
    if isinstance(root, ast.SelectStmt):
        mode = "reader"
    elif isinstance(root, DML):
        mode = "editor"
    elif isinstance(root, DDL):
        mode = "developer"
    else:
        raise ValueError("Unsupported SQL. Use a dedicated administration tool.")
    if read_only and mode != "reader":
        raise ValueError("Expected a read-only SELECT")
    Guard(mode == "reader")(root)
    return mode
