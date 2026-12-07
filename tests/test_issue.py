from threading import Barrier

from tests.http_fixture import ClassroomTest, scenario


class IssueTests(ClassroomTest):
    def test_joint_admission(self):
        round_id = self.open()
        first = self.apply(round_id, 'a', ('ab', 'ac'))
        harmless = self.apply(round_id, 'b', ('abc',))
        narrowing = self.apply(round_id, 'b', ('ab',))
        actual = [first.status, harmless.status, narrowing.status]
        self.assertEqual(actual, [200, 200, 409])
        self.assertEqual(narrowing.value('data-error'), 'unsafe-issue')
        self.assertIsNone(narrowing.value('data-card'))
        a = first.value('data-card')
        b = harmless.value('data-card')
        page_b = self.receive('b', round_id, b)
        shown_b = self.submit('b', page_b.form(f'show-{b}'), hint='abc')
        page_a = self.receive('a', round_id, a)
        shown_a = self.submit('a', page_a.form(f'show-{a}'), hint='ac')
        visible = [shown_a.value('data-options'), shown_b.value('data-options')]
        self.assertEqual(visible, ['a,c', 'a,b,c'])
        self.assertEqual({a, b}, {tag['data-card'] for tag in (first.tags + harmless.tags) if 'data-card' in tag})
        scenario('v4', {'a': ['ab', 'ac'], 'b_applications': ['abc', 'ab']}, [200, 200, 409], actual,
                 ['a,c', 'a,b,c'], visible, ['issue/admission.py', 'issue/register.py', 'desk/show.py'],
                 'ab 与 ac 是甲的一组互斥选择。ac∩ab 只剩 a，每个集合与 abc 相交则不变。')

    def test_v4_concurrent_issue_and_ordered_registration(self):
        pool = self.pool()
        round_id = self.open()
        form_a = self.round_page(round_id).form('issue')
        form_b = self.round_page(round_id).form('issue')
        barrier = Barrier(2, timeout=6)

        def submit_together(form, desk, hints):
            barrier.wait()
            return self.submit('teacher', form, desk=desk, hint=hints)

        future_a = pool.submit(submit_together, form_a, 'a', ['ab', 'ac'])
        future_b = pool.submit(submit_together, form_b, 'b', ['ab'])
        a, b = future_a.result(timeout=14), future_b.result(timeout=14)
        self.assertEqual(sorted([a.status, b.status]), [200, 409])
        self.assertEqual(sum(page.value('data-card') is not None for page in (a, b)), 1)

        ordered = self.open()
        first = self.round_page(ordered).form('issue')
        second = self.round_page(ordered).form('issue')
        with self.hold('teacher', '/issue') as gate:
            pending_http = pool.submit(self.submit, 'teacher', first, desk='a', hint=['ab', 'ac'])
            self.assertTrue(gate.reached.wait(5), '甲的登记响应未到达转发节点')
            rejected = self.submit('teacher', second, desk='b', hint=['ab'])
            self.assertEqual(rejected.value('data-error'), 'unsafe-issue')
        granted = pending_http.result(timeout=14)
        card_id = granted.value('data-card')
        self.assertTrue(card_id)
        self.assertIn(f'show-{card_id}', self.receive('a', ordered, card_id).forms)

    def test_issue_identity_is_set_based_and_refusal_is_stable(self):
        round_id = self.open()
        request_id = self.new_request()
        a = self.apply(round_id, 'a', ('ac', 'ab'), request_id)
        denied_id = self.new_request()
        denied = self.apply(round_id, 'b', ('ab',), denied_id)
        self.assertEqual(denied.status, 409)
        self.restart('teacher')
        duplicate = self.apply(round_id, 'a', ('ab', 'ac', 'ac'), request_id)
        self.assertEqual(duplicate.value('data-card'), a.value('data-card'))
        changed = self.apply(round_id, 'b', ('ab', 'ac'), request_id)
        self.assertEqual(changed.value('data-error'), 'changed-request')
        closed = self.submit('teacher', self.return_form(a.value('data-card')))
        self.assertEqual(closed.value('data-status'), 'unused')
        self.assertEqual(self.apply(round_id, 'b', ('ab',), denied_id).value('data-error'), 'unsafe-issue')
        self.assertEqual(self.apply(round_id, 'b', ('ab',)).status, 200)
