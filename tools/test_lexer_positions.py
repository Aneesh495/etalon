"""Regression coverage for positions after multiline literal tokens."""
import unittest
from clean_engine.lexer import tokenize


class LexerPositions(unittest.TestCase):
    def test_offsets_follow_multiline_string_and_ignored_comments(self):
        tokens = tokenize('foo "one\ntwo" /* comment\n     next */ bar\n  baz')
        self.assertEqual([(t.value,t.line,t.col) for t in tokens],
                         [("foo",1,1), ('"one\ntwo"',1,5), ("bar",3,14), ("baz",4,3)])

    def test_crlf_and_cr_line_endings_do_not_hide_next_token(self):
        tokens = tokenize("foo // comment\rbar\r\n  baz\nqux")
        self.assertEqual([(t.value,t.line,t.col) for t in tokens],
                         [("foo",1,1),("bar",2,1),("baz",3,3),("qux",4,1)])

    def test_cr_lines_in_multiline_literals_and_comments(self):
        tokens=tokenize('a "two\rlines" /* x\r\ny */ b')
        self.assertEqual([(t.value,t.line,t.col) for t in tokens],
                         [("a",1,1), ('"two\rlines"',1,3),("b",3,6)])

    def test_single_line_and_escaped_newline_stay_on_same_source_line(self):
        tokens = tokenize('foo "one\\ntwo" bar')
        self.assertEqual([(t.line,t.col) for t in tokens], [(1,1),(1,5),(1,16)])


if __name__ == "__main__":
    unittest.main()
