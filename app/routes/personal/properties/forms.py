from flask_wtf import FlaskForm
from wtforms import StringField
from wtforms.validators import AnyOf, InputRequired

from app.models.personal.property import AssetType
from app.utils.currency import RATES
from app.utils.forms import Amount, Day, Number, strip

CHECK = "Fill in every field: location, type, currency, both values and the date."


class PropertyForm(FlaskForm):
    """New property / Edit property. Every field is required (the PDFs are read from request.files)."""

    location = StringField("Location", filters=[lambda v: strip(v)[:160] if isinstance(v, str) else v],
                           validators=[InputRequired(CHECK)])
    kind = StringField("Type", validators=[AnyOf(AssetType.values(), message=CHECK)])
    currency = StringField("Currency", validators=[AnyOf(list(RATES), message=CHECK)])
    purchase_value = Number("Purchase value", invalid=CHECK, validators=[InputRequired(CHECK), Amount(CHECK, positive=True)])
    current_value = Number("Current value", invalid=CHECK, validators=[InputRequired(CHECK), Amount(CHECK, positive=True)])
    acquisition_date = Day("Date acquired", invalid=CHECK, validators=[InputRequired(CHECK)])

    def values(self):
        return dict(kind=self.kind.data, currency=self.currency.data, purchase_value=self.purchase_value.data,
                    current_value=self.current_value.data, location=self.location.data,
                    acquired_on=self.acquisition_date.data)
