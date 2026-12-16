from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField
from wtforms.validators import DataRequired, EqualTo, Length, ValidationError

from app.utils.security import password_problems


class BusinessForm(FlaskForm):
    business = StringField("Business username", validators=[DataRequired("Please enter your business username."), Length(max=60)])

    def validate_business(self, field):
        from app.models import Business

        problem = Business.username_problem(field.data)
        if problem:
            raise ValidationError(problem)


class LoginForm(FlaskForm):
    username = StringField("Username", validators=[DataRequired("Please enter your username."), Length(max=64)])
    password = PasswordField("Password", validators=[DataRequired("Please enter your password.")])


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField("Current or temporary password", validators=[DataRequired("Enter your current password.")])
    new_password = PasswordField("New password", validators=[DataRequired("Choose a new password.")])
    confirm_password = PasswordField(
        "Confirm new password",
        validators=[DataRequired("Type the new password again."), EqualTo("new_password", "The two passwords don't match.")],
    )

    def validate_new_password(self, field):
        problems = password_problems(field.data)
        if problems:
            raise ValidationError("Use " + ", ".join(problems) + ".")
        if field.data == self.current_password.data:
            raise ValidationError("Choose a password different from the current one.")


class ForgotPasswordForm(FlaskForm):
    """Business user: username or email. (The platform page uses the same form for its email.)"""

    who = StringField("Username or email", filters=[lambda v: (v or "").strip()],
                      validators=[DataRequired("Enter your username or email."), Length(max=255)])


class ResetPasswordForm(FlaskForm):
    """New password from a "reset your password" email link."""

    new_password = PasswordField("New password", validators=[DataRequired("Choose a new password.")])
    confirm_password = PasswordField(
        "Confirm new password",
        validators=[DataRequired("Type the new password again."), EqualTo("new_password", "The two passwords don't match.")],
    )

    def validate_new_password(self, field):
        problems = password_problems(field.data)
        if problems:
            raise ValidationError("Use " + ", ".join(problems) + ".")


class CodeForm(FlaskForm):
    """The 6-digit code from the sign-in email (business, CountWell Personal and the platform use this form)."""

    code = StringField("6-digit code", filters=[lambda v: "".join(ch for ch in (v or "") if ch.isdigit())],
                       validators=[DataRequired("Enter the 6-digit code from the email."),
                                   Length(min=6, max=6, message="The code has 6 digits.")])
