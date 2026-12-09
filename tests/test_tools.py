"""Tool behaviour, including the errors the model is allowed to hit."""
import pytest

from tools import ToolError, make_tools, run_tool, tool_specs


@pytest.fixture()
def tools(tmp_path):
    return make_tools(tmp_path)


def test_calculate_handles_arithmetic(tools):
    assert run_tool(tools, "calculate", '{"expression": "(21 * 2) + 8"}') == ("50", True)
    assert run_tool(tools, "calculate", '{"expression": "7 / 2"}') == ("3.5", True)


def test_calculate_rejects_code(tools):
    output, ok = run_tool(tools, "calculate", '{"expression": "__import__(\'os\').getcwd()"}')
    assert not ok
    assert output.startswith("error:")


def test_calculate_reports_division_by_zero(tools):
    output, ok = run_tool(tools, "calculate", '{"expression": "1 / 0"}')
    assert not ok
    assert "division by zero" in output


def test_write_then_read_a_file(tools, tmp_path):
    assert run_tool(tools, "write_file", '{"path": "notes/a.txt", "content": "hello"}')[1] is True
    assert (tmp_path / "notes" / "a.txt").read_text() == "hello"
    assert run_tool(tools, "read_file", '{"path": "notes/a.txt"}') == ("hello", True)


def test_file_tools_stay_inside_the_working_directory(tools):
    output, ok = run_tool(tools, "read_file", '{"path": "../outside.txt"}')
    assert not ok
    assert "outside the working directory" in output


def test_list_files(tools):
    run_tool(tools, "write_file", '{"path": "b.txt", "content": "x"}')
    assert run_tool(tools, "list_files", '{"path": "."}')[0].splitlines() == ["b.txt"]


def test_http_get_rejects_other_schemes(tools):
    output, ok = run_tool(tools, "http_get", '{"url": "file:///etc/passwd"}')
    assert not ok
    assert "http" in output


def test_long_output_is_truncated(tools, tmp_path):
    run_tool(tools, "write_file", '{"path": "big.txt", "content": "' + "x" * 9000 + '"}')
    output, ok = run_tool(tools, "read_file", '{"path": "big.txt"}')
    assert ok
    assert "truncated at 4000 characters" in output


def test_unknown_tool_and_bad_arguments_are_errors_not_crashes(tools):
    assert run_tool(tools, "nope", "{}")[1] is False
    assert run_tool(tools, "calculate", "not json")[1] is False
    assert run_tool(tools, "calculate", "[]")[1] is False
    assert run_tool(tools, "calculate", '{"wrong": "key"}')[1] is False


def test_tool_specs_are_stable_and_complete(tools):
    names = [spec["function"]["name"] for spec in tool_specs(tools)]
    assert names == sorted(names)
    assert set(names) == {
        "calculate",
        "csv_query",
        "http_get",
        "list_files",
        "read_file",
        "write_file",
    }
    for spec in tool_specs(tools):
        assert spec["type"] == "function"
        assert spec["function"]["parameters"]["type"] == "object"


def test_tool_error_type_is_raised_by_the_function_itself(tools):
    with pytest.raises(ToolError):
        tools["read_file"].func("missing.txt")


def _write_csv(tmp_path, name="data.csv", text=None):
    path = tmp_path / name
    path.write_text(
        text
        or "id,kind,amount\nA1,rent,900\nA2,food,40\nA3,rent,1200\n",
        encoding="utf-8",
    )
    return path


def test_csv_query_filters_by_column(tools, tmp_path):
    _write_csv(tmp_path)
    output, ok = run_tool(tools, "csv_query", '{"path": "data.csv", "column": "kind", "value": "rent"}')

    assert ok is True
    assert "2 matching" in output
    assert "A1" in output and "A3" in output and "A2" not in output


def test_csv_query_is_case_insensitive(tools, tmp_path):
    _write_csv(tmp_path)
    output, ok = run_tool(tools, "csv_query", '{"path": "data.csv", "column": "kind", "value": "RENT"}')
    assert ok is True
    assert "2 matching" in output


def test_csv_query_samples_when_no_column_is_given(tools, tmp_path):
    _write_csv(tmp_path)
    output, ok = run_tool(tools, "csv_query", '{"path": "data.csv", "limit": 2}')
    assert ok is True
    assert "3 rows scanned" in output
    assert "showing 2" in output


def test_csv_query_reports_an_unknown_column(tools, tmp_path):
    _write_csv(tmp_path)
    output, ok = run_tool(tools, "csv_query", '{"path": "data.csv", "column": "nope", "value": "x"}')
    assert ok is False
    assert "has no column" in output
    assert "id, kind, amount" in output


def test_csv_query_says_when_nothing_matches(tools, tmp_path):
    _write_csv(tmp_path)
    output, ok = run_tool(tools, "csv_query", '{"path": "data.csv", "column": "kind", "value": "travel"}')
    assert ok is True
    assert "no matching rows" in output


def test_csv_query_stays_inside_the_working_directory(tools):
    output, ok = run_tool(tools, "csv_query", '{"path": "../outside.csv"}')
    assert ok is False
    assert "outside the working directory" in output
