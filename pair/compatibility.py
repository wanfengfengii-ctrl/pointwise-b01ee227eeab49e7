from author.hints import Hint
from lesson.core import Problem


def hint_index(version):
    return {hint.id: hint for hint in version.hints}


def retain_together(left: Hint, right: Hint):
    return frozenset(left.option_ids) & frozenset(right.option_ids)


def compatible(left: Hint, right: Hint):
    return len(retain_together(left, right)) >= 2


def _resolve_menu(version, hint_ids, desk):
    index = hint_index(version)
    menu = []
    seen = set()
    for hint_id in hint_ids:
        if hint_id in seen:
            raise Problem('duplicate-hint', f'{desk}桌菜单内的提示编号不可重复。')
        seen.add(hint_id)
        hint = index.get(hint_id)
        if hint is None:
            raise Problem('unknown-hint', '菜单引用了题版中不存在的提示。', 404)
        menu.append(hint)
    if not menu:
        raise Problem('empty-menu', f'{desk}桌菜单不能为空。', 409)
    return tuple(menu)


def validate_menus(version, a_hint_ids, b_hint_ids):
    """开轮资格：两菜单非空，每项在对桌至少有一项合看后保留两个候选。"""
    menu_a = _resolve_menu(version, a_hint_ids, '甲')
    menu_b = _resolve_menu(version, b_hint_ids, '乙')
    for hint in menu_a:
        if not any(compatible(hint, other) for other in menu_b):
            raise Problem('disqualified-menu', '甲桌有提示无法与乙桌任何提示相容，合看候选不足两个。', 409)
    for hint in menu_b:
        if not any(compatible(hint, other) for other in menu_a):
            raise Problem('disqualified-menu', '乙桌有提示无法与甲桌任何提示相容，合看候选不足两个。', 409)
    return menu_a, menu_b


def compatible_choice(hint, menu):
    return any(compatible(hint, other) for other in menu)
