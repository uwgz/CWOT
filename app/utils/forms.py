"""Small pieces shared by the forms.py files."""
import math

from wtforms import DateField, FloatField, IntegerField
from wtforms.validators import ValidationError

from app.utils.currency import MAX_AMOUNT


def strip(value):
    return value.strip() if isinstance(value, str) else value


def lower(value):
    return value.strip().lower() if isinstance(value, str) else value


def first_error(form, fallback="Check the form and try again."):
    """The first message of a form that didn't validate, for a toast ("Enter an amount")."""
    for errors in form.errors.values():
        if errors:
            return errors[0] if isinstance(errors[0], str) else fallback
    return fallback


class Amount:
    """A real number below MAX_AMOUNT, optionally positive."""

    def __init__(self, message, positive=False, allow_zero=True):
        self.message, self.positive, self.allow_zero = message, positive, allow_zero

    def __call__(self, form, field):
        v = field.data
        if v is None:
            return
        if not math.isfinite(v) or abs(v) > MAX_AMOUNT:
            raise ValidationError(self.message)
        if self.positive and (v < 0 or (v == 0 and not self.allow_zero)):
            raise ValidationError(self.message)


# ---- fields that say what's wrong in plain words (instead of "Not a valid float value.") --------

class _PlainMessage:
    def __init__(self, label=None, validators=None, invalid="Check this value.", **kwargs):
        super().__init__(label, validators, **kwargs)
        self.invalid = invalid

    def process_formdata(self, valuelist):
        try:
            super().process_formdata(valuelist)
        except ValueError:
            self.data = None
            raise ValueError(self.invalid)


class Number(_PlainMessage, FloatField):
    """A number with decimals (amounts in any currency)."""


class WholeNumber(_PlainMessage, IntegerField):
    """A whole number (ids from the pop-ups' lists)."""


class Day(_PlainMessage, DateField):
    """A date from <input type="date"> (YYYY-MM-DD)."""


class MoneyField(IntegerField):
    """An amount typed normally ('1,250.50') and kept in the smallest unit (validators see that). The box's step
    follows the currency. currency: a function giving another currency."""

    def __init__(self, *args, currency=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._currency = currency

    def _cur(self):
        from app.utils.money import current_currency

        return self._currency() if self._currency else current_currency()

    def process_formdata(self, valuelist):
        from app.utils.money import AmountError, parse

        if not valuelist:
            return
        try:
            self.data = parse(valuelist[0], self._cur())
        except AmountError as e:
            self.data = None
            raise ValueError(str(e)) from None

    def validate(self, form, extra_validators=()):
        ok = super().validate(form, extra_validators)
        if self.process_errors and self.raw_data and str(self.raw_data[0]).strip():
            self.errors = [self.process_errors[-1]]     # "Use at most 2 decimals" says more than "Enter an amount"
        return ok

    def _value(self):
        from app.utils.money import plain

        if self.raw_data:
            return self.raw_data[0]
        return plain(self.data, self._cur()) if self.data is not None else ""

    def __call__(self, **kwargs):
        from app.utils.money import decimals

        places = decimals(self._cur())
        step = "1" if not places else "0." + "0" * (places - 1) + "1"
        kwargs["step"] = step
        if str(kwargs.get("min", "")) == "1":
            kwargs["min"] = step                      # "more than zero", in this currency
        kwargs.setdefault("inputmode", "decimal" if places else "numeric")
        return super().__call__(**kwargs)
