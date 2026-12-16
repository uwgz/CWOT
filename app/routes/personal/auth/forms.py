"""The CountWell Personal sign-in forms. Forgot / reset use the same forms and rules as the business sign-in."""
from flask_wtf import FlaskForm
from wtforms import EmailField, HiddenField, PasswordField, StringField
from wtforms.validators import DataRequired, Length

from app.routes.business.auth.forms import ForgotPasswordForm as _ForgotPasswordForm
from app.routes.business.auth.forms import ResetPasswordForm  # noqa: F401  (same new-password rules everywhere)
from app.utils.forms import lower


class LoginForm(FlaskForm):
    email = EmailField("Email", filters=[lower], validators=[DataRequired("Enter your email."), Length(max=255)])
    password = PasswordField("Password", validators=[DataRequired("Enter your password."), Length(max=128)])
    next = HiddenField()


class ForgotPasswordForm(_ForgotPasswordForm):
    who = StringField("Email", filters=[lower], validators=[DataRequired("Enter your email."), Length(max=255)])
