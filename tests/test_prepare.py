from tests.http_fixture import ClassroomTest, QUESTION


class PrepareTests(ClassroomTest):
    def test_v1_prepare_and_student_page(self):
        home = self.request('teacher', '/')
        saved = self.submit('teacher', home.form('question'), **QUESTION)
        self.assertEqual(saved.status, 200)
        round_id = self.open(saved.value('data-version'))
        student = self.request('teacher', f'/student?round={round_id}')
        self.assertIn(QUESTION['prompt'], student.body)
        for label in ('a · 清', 'b · 晴', 'c · 请'):
            self.assertIn(label, student.body)
        self.assertIsNone(student.value('data-answer'))
        self.assertNotIn('先听平声', student.body)
        self.assertNotIn('教员', student.body.replace(QUESTION['prompt'], ''))

    def test_v2_foreign_option_and_excluded_correct_are_rejected(self):
        original = self.prepare()
        for hints, code in (('ab|平声|a,b,d', 'foreign-option'), ('bc|其他|b,c', 'hint-excludes-correct'),
                            ('ab|平声|a,a,b', 'invalid-hint-options')):
            with self.subTest(code=code):
                result = self.request('teacher', '/questions', QUESTION | {'hints': hints})
                self.assertEqual(result.status, 400)
                self.assertEqual(result.value('data-error'), code)
                self.assertIsNone(result.value('data-version'))
                self.assertIn(hints, result.body)
        self.open(original)

    def test_v1_version_pin_and_unknown_version(self):
        old = self.prepare()
        old_round = self.open(old)
        newer = self.prepare(prompt='请选择修订题面的字', options='a|青\nb|情\nc|轻',
                             correct='b', hints='ab|修订提示|a,b')
        self.assertNotEqual(old, newer)
        new_round = self.open(newer)
        old_student = self.request('teacher', f'/student?round={old_round}')
        new_student = self.request('teacher', f'/student?round={new_round}')
        self.assertIn(QUESTION['prompt'], old_student.body)
        self.assertIn('a · 清', old_student.body)
        self.assertNotIn('修订题面', old_student.body)
        self.assertIn('请选择修订题面的字', new_student.body)
        self.assertIn('a · 青', new_student.body)
        absent = self.request('teacher', '/rounds', {'version': 'missing-version'})
        self.assertEqual(absent.status, 404)
        self.assertEqual(absent.value('data-error'), 'unknown-version')
        self.assertIsNone(absent.value('data-round'))
        self.reveal(old_round)
        self.assertEqual(self.request('teacher', f'/student?round={old_round}').value('data-answer'), 'a')

    def test_v1_repeat_initialization_and_sample(self):
        original = self.roles['teacher'][0].install_sample()
        round_id = self.open(original)
        edited = self.prepare(draft_key='qinghe-evening', prompt='已改过的样例', options='a|青\nb|晴\nc|请')
        edit_round = self.open(edited)
        card = self.card(round_id, 'a', ('abc',))
        self.assertEqual(self.receive('a', round_id, card).status, 200)
        for role in ('teacher', 'a', 'b'):
            self.restart(role)
        self.assertEqual(self.roles['teacher'][0].install_sample(), original)
        self.assertIn('已改过的样例', self.request('teacher', f'/student?round={edit_round}').body)
        self.assertIn('a · 清', self.request('teacher', f'/student?round={round_id}').body)
        self.assertIn(f'show-{card}', self.request('a', f'/desk?round={round_id}').forms)
        self.open(edited)
