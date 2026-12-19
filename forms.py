from flask_wtf import FlaskForm
from wtforms import (
    StringField,
    SubmitField,
    PasswordField,
    TextAreaField,
    SelectMultipleField,
    FieldList,
)
from wtforms.validators import DataRequired, Email, Length


class LoginForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    submit = SubmitField("Zaloguj się")


class RegisterForm(FlaskForm):
    name = StringField("Username", validators=[DataRequired(), Length(min=2, max=80)])
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=150)])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=6, max=128)])
    submit = SubmitField("Załóż konto")


class AddTaskForm(FlaskForm):
    title = StringField("Task Title", validators=[DataRequired(), Length(min=2, max=200)])
    description = TextAreaField("Task Description", validators=[DataRequired(), Length(min=2, max=2000)])
    checklist = FieldList(StringField("Item", validators=[DataRequired(), Length(max=255)]), min_entries=1)
    users = SelectMultipleField(
        "Assign Users",
        coerce=int,
        validators=[DataRequired()],
    )
    submit = SubmitField("Utwórz zadanie")


class MessageForm(FlaskForm):
    content = TextAreaField("Message", validators=[DataRequired(), Length(min=1, max=4000)])
