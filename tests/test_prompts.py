from app.prompts import active_version, get_prompt, render


def test_active_version_exists():
    assert active_version()


def test_templates_have_their_placeholders():
    assert "{sources}" in get_prompt("answer_user")
    assert "{question}" in get_prompt("answer_user")
    assert "{problem}" in get_prompt("retry_feedback")


def test_render_does_not_rescan_inserted_text():
    assert render("A {x} B", x="{y}", y="NO") == "A {y} B"