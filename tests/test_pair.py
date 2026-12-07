from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from tests.http_fixture import ClassroomTest, scenario


PAIR_QUESTION = {
    'draft_key': 'pair-evening', 'prompt': '请选择教员读出的字',
    'options': 'a|清\nb|晴\nc|请\nd|明', 'correct': 'a',
    'hints': 'ab|先听平声|a,b\nac|留意字头|a,c\nabc|再听一遍|a,b,c',
}


class PairTests(ClassroomTest):
    def prepare_pair(self):
        result = self.request('teacher', '/questions', PAIR_QUESTION)
        self.assertEqual(result.status, 200, result.body)
        return result.value('data-version')

    def open_pair(self, version=None, a_hints=('ab', 'ac', 'abc'), b_hints=('ab', 'ac', 'abc')):
        version = version or self.prepare_pair()
        home = self.request('teacher', f'/questions?version={version}')
        form = home.form('pair-open')
        response = self.submit('teacher', form, a_hint=list(a_hints), b_hint=list(b_hints))
        return response, version

    def pair_round(self, response):
        round_id = response.value('data-round')
        self.assertTrue(round_id)
        self.assertEqual(response.value('data-pair-round'), '1')
        return round_id

    def pair_receive(self, desk, round_id):
        home = self.request(desk, f'/desk?round={round_id}')
        return self.submit(desk, home.form('pair-receive'))

    def pair_show_form(self, desk, round_id):
        home = self.request(desk, f'/desk?round={round_id}')
        return home.form(f'pair-show-{round_id}')

    def pair_show(self, desk, round_id, hint, request_id=None):
        form = self.pair_show_form(desk, round_id)
        changes = {'hint': hint}
        if request_id is not None:
            changes['request'] = request_id
        return self.submit(desk, form, **changes)

    def pair_collect(self, round_id):
        page = self.request('teacher', f'/pair/round?round={round_id}')
        return self.submit('teacher', page.form('pair-collect'))

    def test_pair_open_requires_cross_compatible_menus(self):
        version = self.prepare_pair()
        good, _ = self.open_pair(version)
        self.assertEqual(good.status, 200, good.body)
        round_id = self.pair_round(good)
        # 两桌各领回完整菜单。
        for desk in ('a', 'b'):
            page = self.pair_receive(desk, round_id)
            self.assertEqual(page.status, 200, page.body)
            hints = [tag['data-menu-hint'] for tag in page.tags if 'data-menu-hint' in tag]
            self.assertEqual(sorted(hints), ['ab', 'abc', 'ac'])

        # 单给甲 ab、单给乙 ac：ab∩ac 只剩 a，无法开成。
        bad, _ = self.open_pair(version, ('ab',), ('ac',))
        self.assertEqual(bad.status, 409)
        self.assertEqual(bad.value('data-error'), 'disqualified-menu')
        self.assertIsNone(bad.value('data-round'))

        # 空菜单拒开。
        empty, _ = self.open_pair(version, (), ('ab',))
        self.assertEqual(empty.status, 409)

    def test_either_desk_may_show_first_even_with_teacher_down(self):
        version = self.prepare_pair()
        first, _ = self.open_pair(version)
        round_id = self.pair_round(first)
        self.pair_receive('a', round_id)
        self.pair_receive('b', round_id)
        # 教员停机：阻断教员台所有交换，但桌间仍联通。
        self.relay.block('teacher', '/pair/wire/display')
        self.relay.block('teacher', '/pair/wire/menu')
        for desk, hint, options in (('a', 'ab', 'a,b'), ('b', 'ac', 'a,c')):
            page = self.pair_show(desk, round_id, hint)
            self.assertEqual(page.status, 200, page.body)
            self.assertEqual(page.value('data-status'), 'shown')
            self.assertEqual(page.value('data-options'), options)
            self.assertTrue(page.value('data-display'))
        # 两桌均已实显；每桌每轮只能正式出示一次，另号首办拒。
        again = self.pair_show('a', round_id, 'abc')
        self.assertEqual(again.status, 409)
        self.assertEqual(again.value('data-error'), 'already-shown')

    def test_simultaneous_conflict_one_wins_one_refused_then_reselect(self):
        version = self.prepare_pair()
        round_id = self.pair_round(self.open_pair(version)[0])
        self.pair_receive('a', round_id)
        self.pair_receive('b', round_id)
        pool = self.pool()
        barrier = Barrier(2, timeout=6)
        form_a = self.pair_show_form('a', round_id)
        form_b = self.pair_show_form('b', round_id)

        def submit_together(form, desk, hint):
            barrier.wait()
            return self.submit(desk, form, hint=hint)

        future_a = pool.submit(submit_together, form_a, 'a', 'ab')
        future_b = pool.submit(submit_together, form_b, 'b', 'ac')
        result_a = future_a.result(timeout=14)
        result_b = future_b.result(timeout=14)
        statuses = sorted(result.status for result in (result_a, result_b))
        self.assertEqual(statuses, [200, 409])
        winner = result_a if result_a.status == 200 else result_b
        loser = result_b if result_a.status == 200 else result_a
        self.assertEqual(loser.value('data-error'), 'simultaneous-conflict')
        self.assertIsNone(loser.value('data-display'))
        self.assertTrue(winner.value('data-display'))

        # 拒办桌用新操作号改选与对桌全菜单相容的 abc，取得自己的原执。
        reselect = self.pair_show(loser is result_a and 'a' or 'b', round_id, 'abc')
        self.assertEqual(reselect.status, 200, reselect.body)
        self.assertEqual(reselect.value('data-options'), 'a,b,c')
        self.assertTrue(reselect.value('data-display'))
        # 合看仍至少两个候选。
        displays = self.pair_collect(round_id)
        self.assertEqual(displays.status, 200, displays.body)
        self.assertEqual(displays.value('data-pair-collected'), '1')

    def test_pending_survives_disconnect_and_resumes_by_request_id(self):
        version = self.prepare_pair()
        # 甲菜单 ab+ac+abc、乙菜单 ac+abc：ab 对乙并非全菜单相容（与 ac 冲突）。
        opened, _ = self.open_pair(version, ('ab', 'ac', 'abc'), ('ac', 'abc'))
        round_id = self.pair_round(opened)
        # 先正常领甲菜单（含对桌菜单快照），随后清空对桌快照并断联，
        # 制造甲无法核对对桌、ab 不能离线定论的待查。
        self.pair_receive('a', round_id)
        self.relay.block('b', '/pair/wire/check')
        self.relay.block('b', '/pair/wire/menu')
        import sqlite3
        conn = sqlite3.connect(self.roles['a'][0].db_path)
        try:
            conn.execute('UPDATE pair_menus SET peer_menu = NULL WHERE round_id = ?', (round_id,))
            conn.commit()
        finally:
            conn.close()
        pending_request = self.new_request()
        pending = self.request('a', '/pair/show', {
            'round': round_id, 'hint': 'ab', 'request': pending_request})
        self.assertEqual(pending.status, 202)
        self.assertEqual(pending.value('data-status'), 'pending')
        self.assertIsNone(pending.value('data-display'))
        self.assertNotIn('先听平声', pending.body)  # 待查页不显本次正文

        # 同号改参 409；待查中另号改选 409。
        changed = self.request('a', '/pair/show', {
            'round': round_id, 'hint': 'ac', 'request': pending_request})
        self.assertEqual(changed.status, 409)
        self.assertEqual(changed.value('data-error'), 'changed-request')
        other = self.request('a', '/pair/show', {
            'round': round_id, 'hint': 'ac', 'request': self.new_request()})
        self.assertEqual(other.status, 409)
        self.assertEqual(other.value('data-error'), 'pending-switch')

        # 恢复联通，乙领存，甲复领补取对桌菜单，再沿原操作号续办至定论。
        self.relay.unblock('b', '/pair/wire/check')
        self.relay.unblock('b', '/pair/wire/menu')
        self.pair_receive('b', round_id)
        self.pair_receive('a', round_id)
        resume = self.submit('a', pending.form('pair-resume'))
        self.assertEqual(resume.status, 200, resume.body)
        self.assertEqual(resume.value('data-status'), 'shown')
        display = resume.value('data-display')
        self.assertTrue(display)
        # 成功后同号同参重投返回同一出示号。
        replay = self.submit('a', pending.form('pair-resume'))
        self.assertEqual(replay.value('data-display'), display)

    def test_offline_show_when_peer_idle_and_restart_replays(self):
        version = self.prepare_pair()
        round_id = self.pair_round(self.open_pair(version)[0])
        self.pair_receive('a', round_id)
        self.pair_receive('b', round_id)
        # 桌间断联：对桌没有在办或实显（空闲），与对桌全菜单相容的 abc 仍可直接实显。
        self.relay.block('b', '/pair/wire/check')
        shown = self.pair_show('a', round_id, 'abc')
        self.assertEqual(shown.status, 200, shown.body)
        number = shown.value('data-display')
        # 对桌本地空闲，无在办无实显，也可实显。
        self.relay.block('a', '/pair/wire/check')
        shown_b = self.pair_show('b', round_id, 'abc')
        self.assertEqual(shown_b.status, 200)
        # 重开本桌进程，原出示号仍可复领。
        self.restart('a')
        lookup = self.request('a', f'/display?number={number}')
        self.assertEqual(lookup.value('data-display'), number)

    def test_lost_request_and_lost_response_resume_by_request_id(self):
        version = self.prepare_pair()
        # 用非全相容菜单，使断联时无法离线实显，只能留待查。
        opened, _ = self.open_pair(version, ('ab', 'ac', 'abc'), ('ac', 'abc'))
        round_id = self.pair_round(opened)
        self.pair_receive('a', round_id)
        self.pair_receive('b', round_id)
        # 清空甲的对桌菜单快照，模拟对桌菜单不可知。
        import sqlite3
        conn = sqlite3.connect(self.roles['a'][0].db_path)
        try:
            conn.execute('UPDATE pair_menus SET peer_menu = NULL WHERE round_id = ?', (round_id,))
            conn.commit()
        finally:
            conn.close()
        # 申请桌无法确认结论：对桌应答被丢弃，待查页不显正文与原执。
        pending_request = self.new_request()
        dropped = self.relay.once('b', '/pair/wire/check', 'drop-response')
        result = self.request('a', '/pair/show', {
            'round': round_id, 'hint': 'ab', 'request': pending_request})
        self.assertTrue(dropped.reached.is_set())
        self.assertEqual(result.status, 202)
        self.assertIsNone(result.value('data-display'))
        self.assertNotIn('先听平声', result.body)
        # 联通后复领补取对桌菜单，沿原操作号续办至定论；重投返回同一出示号。
        resumed_page = self.pair_receive('a', round_id)
        resumed = self.submit('a', result.form('pair-resume'))
        self.assertEqual(resumed.status, 200, resumed.body)
        display = resumed.value('data-display')
        replay = self.submit('a', result.form('pair-resume'))
        self.assertEqual(replay.value('data-display'), display)

        # 请求未到达的一轮：check 请求被丢弃，申请留待查，恢复后续办成功。
        opened2, _ = self.open_pair(version, ('ab', 'ac', 'abc'), ('ac', 'abc'))
        other = self.pair_round(opened2)
        self.pair_receive('a', other)
        self.pair_receive('b', other)
        conn = sqlite3.connect(self.roles['a'][0].db_path)
        try:
            conn.execute('UPDATE pair_menus SET peer_menu = NULL WHERE round_id = ?', (other,))
            conn.commit()
        finally:
            conn.close()
        lost = self.relay.once('b', '/pair/wire/check', 'drop-request')
        pending = self.request('a', '/pair/show', {
            'round': other, 'hint': 'ab', 'request': self.new_request()})
        self.assertTrue(lost.reached.is_set())
        self.assertEqual(pending.status, 202)
        self.pair_receive('a', other)
        settled = self.submit('a', pending.form('pair-resume'))
        self.assertEqual(settled.status, 200)
        self.assertTrue(settled.value('data-display'))

    def test_collect_reveal_review_gate_and_cross_round_reject(self):
        version = self.prepare_pair()
        round_id = self.pair_round(self.open_pair(version)[0])
        self.pair_receive('a', round_id)
        self.pair_receive('b', round_id)
        shown_a = self.pair_show('a', round_id, 'ab')
        display_a = shown_a.value('data-display')
        # 只核回一桌时，揭晓与封存均不办成。
        self.relay.block('b', '/pair/wire/display')
        partial = self.pair_collect(round_id)
        self.assertEqual(partial.status, 202)
        self.assertEqual(partial.value('data-pair-collected'), '0')
        blocked_reveal = self.reveal(round_id)
        self.assertEqual(blocked_reveal.status, 409)
        self.assertEqual(blocked_reveal.value('data-error'), 'pair-not-collected')
        blocked_seal = self.seal(round_id)
        self.assertEqual(blocked_seal.status, 409)
        # 乙实显后核齐。
        self.relay.unblock('b', '/pair/wire/display')
        shown_b = self.pair_show('b', round_id, 'abc')
        display_b = shown_b.value('data-display')
        collected = self.pair_collect(round_id)
        self.assertEqual(collected.status, 200)
        revealed = self.reveal(round_id)
        self.assertEqual(revealed.value('data-reveal'), revealed.value('data-reveal'))
        self.assertTrue(revealed.value('data-reveal'))
        sealed = self.seal(round_id)
        review_id = sealed.value('data-review')
        self.assertTrue(review_id)
        self.assertEqual(sealed.value('data-review-kind'), 'pair')
        evidence = sealed.evidence()
        self.assertEqual({item['desk'] for item in evidence}, {'a', 'b'})
        self.assertEqual({item['display'] for item in evidence}, {display_a, display_b})
        # 按原复盘号重开读回。
        self.restart('teacher')
        review = self.request('teacher', f'/review?number={review_id}')
        self.assertEqual(review.value('data-review-kind'), 'pair')
        self.assertEqual({item['display'] for item in review.evidence()}, {display_a, display_b})

    def test_collect_rejects_cross_round_and_normal_rounds_keep_working(self):
        version = self.prepare_pair()
        round_id = self.pair_round(self.open_pair(version)[0])
        other_id = self.pair_round(self.open_pair(version)[0])
        self.pair_receive('a', round_id)
        self.pair_receive('b', round_id)
        self.pair_receive('a', other_id)
        self.pair_receive('b', other_id)
        # 在另一轮出示：教员按轮拉取，本轮核收时该轮证据不会串入。
        self.pair_show('a', other_id, 'ab')
        self.pair_show('b', other_id, 'abc')
        cross = self.pair_collect(round_id)
        self.assertEqual(cross.status, 202)
        self.assertEqual(cross.value('data-pair-collected'), '0')
        # 本轮两桌出示兼容提示后核齐。
        self.pair_show('a', round_id, 'ab')
        self.pair_show('b', round_id, 'abc')
        ok = self.pair_collect(round_id)
        self.assertEqual(ok.status, 200, ok.body)
        self.assertEqual(ok.value('data-pair-collected'), '1')

    def test_pair_round_rejects_normal_issue_and_return(self):
        version = self.prepare_pair()
        round_id = self.pair_round(self.open_pair(version)[0])
        # 双桌轮的普通发牌入口拒办（教员页不再渲染普通发牌表单，故直接提交）。
        issue = self.request('teacher', '/issue', {
            'round': round_id, 'desk': 'a', 'request': self.new_request(), 'hint': ['ab']})
        self.assertEqual(issue.status, 409)
        self.assertEqual(issue.value('data-error'), 'pair-round-rejected')
        # 普通收牌入口同样拒办。
        returning = self.request('teacher', '/return', {
            'round': round_id, 'card': 'nonexistent-card', 'request': self.new_request()})
        self.assertEqual(returning.status, 409)
        self.assertEqual(returning.value('data-error'), 'pair-round-rejected')
        # 普通轮与双桌轮互不影响：普通轮无牌即可揭晓。
        normal = self.open()
        self.assertEqual(self.reveal(normal).status, 200)

    def test_pair_validation_status_codes(self):
        version = self.prepare_pair()
        round_id = self.pair_round(self.open_pair(version)[0])
        # 格式错误 400：缺字段。
        malformed = self.request('a', '/pair/receive', {})
        self.assertEqual(malformed.status, 400)
        # 未知轮次 404。
        unknown = self.request('a', '/pair/receive', {'round': 'deadbeefdeadbeef'})
        self.assertEqual(unknown.status, 404)
        # 已领存后选择不在本桌菜单内的合法编号 409。
        self.pair_receive('a', round_id)
        outside = self.pair_show('a', round_id, 'zz')
        self.assertEqual(outside.status, 409)
        self.assertEqual(outside.value('data-error'), 'outside-menu')
        # 未领存轮次上的出示 404。
        fresh_round = self.pair_round(self.open_pair(version)[0])
        not_received = self.request('a', '/pair/show', {
            'round': fresh_round, 'hint': 'ab', 'request': self.new_request()})
        self.assertEqual(not_received.status, 404)
        self.assertEqual(not_received.value('data-error'), 'unknown-pair-round')
