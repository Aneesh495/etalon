"""Regression coverage for positions after multiline literal tokens."""
import unittest
from clean_engine.lexer import tokenize


class LexerPositions(unittest.TestCase):
    def test_offsets_follow_multiline_string_and_ignored_comments(self):
        tokens = tokenize('foo "one\ntwo" /* comment\n     next */ bar\n  baz')
        self.assertEqual([(t.value,t.line,t.col) for t in tokens],
                         [("foo",1,1), ('"one\ntwo"',1,5), ("bar",3,14), ("baz",4,3)])

    def test_single_line_and_escaped_newline_stay_on_same_source_line(self):
        tokens = tokenize('foo "one\\ntwo" bar')
        self.assertEqual([(t.line,t.col) for t in tokens], [(1,1),(1,5),(1,16)])


if __name__ == "__main__":
    unittest.main()
