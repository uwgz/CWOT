

def test_a_button_has_no_backup_link_under_it(app):
    from app.utils.mail import render_email
    with app.test_request_context():
        html, text = render_email(title="Welcome", intro="Hi", button=("Sign in", "/firm/login"))
    assert "Button not working" not in html and html.count("/firm/login") == 1     # just the button
    assert "Sign in: http" in text                                                 # (plain text: the link itself)
