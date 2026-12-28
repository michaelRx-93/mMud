"""Unit tests for the zMUD ``#command`` interpreter and alias store."""

from __future__ import annotations

from scripting import AliasStore, interpret_command
from variables import VariableStore, substitute_variables


def _stores():
    return VariableStore(), AliasStore()


def test_plain_line_not_consumed():
    variables, aliases = _stores()
    result = interpret_command("look", variables, aliases)
    assert not result.consumed
    assert result.echo == ""


def test_var_sets_variable():
    variables, aliases = _stores()
    result = interpret_command("#VAR food bread", variables, aliases)
    assert result.consumed
    assert variables.get("food") == "bread"


def test_var_then_substitute_wiring():
    variables, aliases = _stores()
    interpret_command("#VAR food bread", variables, aliases)
    # The substitution itself lives in variables.py; this checks the wiring
    # a session pane relies on.
    assert substitute_variables("eat @food", variables) == "eat bread"


def test_unvar_deletes():
    variables, aliases = _stores()
    interpret_command("#VAR food bread", variables, aliases)
    interpret_command("#UNVAR food", variables, aliases)
    assert not variables.has("food")


def test_alias_define_and_expand():
    variables, aliases = _stores()
    result = interpret_command("#ALIAS g {look;get gold}", variables, aliases)
    assert result.consumed
    assert aliases.get("g") == "look;get gold"
    assert aliases.expand("g") == "look;get gold"


def test_alias_without_braces():
    variables, aliases = _stores()
    interpret_command("#ALIAS look2 look", variables, aliases)
    assert aliases.get("look2") == "look"


def test_alias_expand_leaves_unknown_token():
    variables, aliases = _stores()
    aliases.add("g", "look")
    # "go" must NOT expand the alias "g" (exact first-token match only).
    assert aliases.expand("go") == "go"


def test_alias_nested_expansion():
    variables, aliases = _stores()
    aliases.add("a", "b")
    aliases.add("b", "look")
    assert aliases.expand("a") == "look"


def test_alias_recursion_is_bounded():
    variables, aliases = _stores()
    aliases.add("x", "x")  # an alias that references itself
    # Must terminate (depth-capped) instead of looping forever.
    result = aliases.expand("x")
    assert isinstance(result, str)


def test_arithmetic_commands():
    variables, aliases = _stores()
    interpret_command("#VAR hp 100", variables, aliases)
    interpret_command("#ADD hp 5", variables, aliases)
    assert variables.get("hp") == "105"
    interpret_command("#SUB hp 10", variables, aliases)
    assert variables.get("hp") == "95"
    interpret_command("#MUL hp 2", variables, aliases)
    assert variables.get("hp") == "190"
    interpret_command("#DIV hp 2", variables, aliases)
    assert variables.get("hp") == "95"


def test_unalias_removes():
    variables, aliases = _stores()
    interpret_command("#ALIAS g {look}", variables, aliases)
    interpret_command("#UNALIAS g", variables, aliases)
    assert not aliases.has("g")


def test_echo_command():
    variables, aliases = _stores()
    result = interpret_command("#ECHO hello world", variables, aliases)
    assert result.consumed
    assert result.echo == "hello world"


def test_unknown_command_not_consumed():
    variables, aliases = _stores()
    # An unrecognised "#..." line is sent as before (no behaviour change).
    result = interpret_command("#FOO bar", variables, aliases)
    assert not result.consumed


def test_bare_hash_not_consumed():
    variables, aliases = _stores()
    result = interpret_command("#", variables, aliases)
    assert not result.consumed


def test_var_brace_wrapped_value_is_stripped():
    variables, aliases = _stores()
    # zMUD stores "#VAR hero {SANITY}" as SANITY - the braces are the
    # value's grouping, not part of it (same rule as #ALIAS bodies).
    result = interpret_command("#VAR hero {SANITY}", variables, aliases)
    assert result.consumed
    assert variables.get("hero") == "SANITY"
    # A value that is not fully brace-wrapped is kept verbatim.
    interpret_command("#VAR mix {a}b", variables, aliases)
    assert variables.get("mix") == "{a}b"