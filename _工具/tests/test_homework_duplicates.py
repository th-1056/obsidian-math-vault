import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import homework_duplicates as hd


class HomeworkDuplicateTests(unittest.TestCase):
    def entry(self, name, text, area='03 代数/02 线性代数'):
        return {'path':area+'/'+name+'.md', 'fm':{},
                'body':'> [!exercise] 题 1\n> '+text+'\n\n## 我的解答\n'}

    def test_same_statement_different_import_id(self):
        a=self.entry('A','证明任意有限维实向量空间上这两个线性变换的矩阵满足 $AB=BA$。')
        b=self.entry('B','证明任意有限维实向量空间上这两个线性变换的矩阵满足 $A B = B A$。')
        self.assertEqual(len(hd.find_duplicates([a,b])['confirmed']),1)
        with self.assertRaises(ValueError):hd.assert_new_homework(b,[a])

    def test_math_difference_and_conditions_survive(self):
        for first,second in [('2x','2^x'),('x>0','x>=0'),('非零向量','任意向量')]:
            a=self.entry('A','判断下列给定实数域上的函数是否满足对应的线性关系：'+first)
            b=self.entry('B','判断下列给定实数域上的函数是否满足对应的线性关系：'+second)
            self.assertFalse(hd.find_duplicates([a,b])['confirmed'])

    def test_other_course_and_self_updates_allowed(self):
        a=self.entry('A','证明任意有限维实向量空间上这两个线性变换的矩阵满足 $AB=BA$。')
        b=self.entry('B',hd.exercise_statement(a['body']),'01 分析/01 数学分析1')
        hd.assert_new_homework(a,[a]);hd.assert_new_homework(b,[a])
        self.assertFalse(hd.find_duplicates([a,b])['confirmed'])

    def test_partial_question_and_generic_heading_not_duplicates(self):
        a=self.entry('A','证明以下结论')
        b=self.entry('B','证明以下结论')
        self.assertFalse(hd.find_duplicates([a,b])['confirmed'])
        a=self.entry('A','设矩阵 $A$ 为实方阵，证明 $A$ 可逆并求出其逆矩阵。')
        b=self.entry('B','设矩阵 $A$ 为实方阵，证明 $A$ 可逆。')
        self.assertFalse(hd.find_duplicates([a,b])['confirmed'])

    def test_number_alone_is_candidate_not_confirmed(self):
        a=self.entry('A','证明整数相关结论');b=self.entry('B','计算矩阵的行列式')
        a['fm']['textbook_refs']=['1.1-1'];b['fm']['textbook_refs']=['1.1-1']
        result=hd.find_duplicates([a,b]);self.assertFalse(result['confirmed'])
        self.assertEqual(len(result['candidates']),1)


if __name__=='__main__':unittest.main()
