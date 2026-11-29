"""Keep the Node test prelude identical to the compiler's emitted helpers."""
from pathlib import Path

from teloce.compiler.generator import SAFE_EXPRESSION_RUNTIME, SHARED_DOM_RUNTIME

ROOT = Path(__file__).parents[2]
PRELUDE = Path(__file__).parent / "compiler-prelude.js"


def test_compiler_prelude_matches_generator():
    expected = (
        "/* Generated from teloce.compiler.generator.SAFE_EXPRESSION_RUNTIME and SHARED_DOM_RUNTIME.\n"
        "   Regenerate with tests/runtime/test_compiler_prelude.py. Do not edit by hand. */\n"
        + SAFE_EXPRESSION_RUNTIME + "\n" + SHARED_DOM_RUNTIME
    )
    assert PRELUDE.read_text(encoding="utf-8") == expected, (
        "tests/runtime/compiler-prelude.js is stale; regenerate it from the generator constants."
    )
