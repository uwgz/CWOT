"""Import every model here so Flask-Migrate sees them."""
from app.models.business.audit import AuditLog
from app.models.business.attendance import Attendance
from app.models.business.weekly_report import WeeklyReport
from app.models.business.task import Task, TaskDone
from app.models.business.message import Message, MessageRead
from app.models.business.business import Business
from app.models.business.notification import Notification
from app.models.platform import PlatformAdmin
from app.models.personal.finance import PersonalAccount, PersonalGoal, PersonalLoan, PersonalTransaction
from app.models.personal.journal import PersonalJournalEntry
from app.models.personal.notification import PersonalNotification
from app.models.personal.property import PersonalProperty, PersonalPropertyDocument
from app.models.personal.tracker import PersonalTracker
from app.models.personal.user import PersonalPasswordReset, PersonalProfilePhoto, PersonalSetting, PersonalUser
from app.models.business.document import BusinessDocument
from app.models.business.survey import Survey, SurveyResponse
from app.models.business.business_audit import BusinessAudit, BusinessAuditPhoto
from app.models.business.work_report import WorkReport, WorkReportFile, WorkReportForm
from app.models.business.tracker import BusinessTracker
from app.models.quote import Quote
from app.models.business.employee import Employee
from app.models.business.rental import RentalItem
from app.models.schema_mark import SchemaMark
from app.models.fx_rate import FxRate
from app.models.submit_once import SubmitOnce
from app.models.rate_hit import RateHit
from app.models.api_token import ApiToken
from app.models.business.txn_counter import TxnCounter
from app.models.download_code import DownloadCode
from app.models.insight import InsightText
from app.models.business.offline_session import OfflineSession
from app.models.business.finance import FinanceSettings, Transaction
from app.models.login_code import LoginCode
from app.models.feature_payment import FeaturePayment, PersonalFeaturePayment
from app.models.owner import OwnerLink, OwnerTransfer
from app.models.business.partner import Partner
from app.models.business.payroll import SalaryPayment
from app.models.business.sales import OrderStep, Sale, SaleItem
from app.models.business.tax import ProductType, TaxRate
from app.models.business.goal import BusinessGoal
from app.models.business.production import ProductionDraft, ProductionRun, ProductionUse, Recipe, RecipeInput
from app.models.business.returns import ReturnLine, StockReturn
from app.models.business.history import RecordEvent
from app.models.business.proof import Proof
from app.models.business.payment_detail import PaymentDetail
from app.models.announcement import Announcement
from app.models.platform_setting import PlatformSetting
from app.models.blog import BlogPost, NewsSubscriber
from app.models.business.seen import SeenMark
from app.models.business.stock import Location, Product, ProductLocation, ProductPhoto, ShelfLevel, ShelfName, StockMovement, StockTransfer
from app.models.subscription import PersonalSubscriptionPayment, PlatformNotification, SubscriptionPayment
from app.models.business.user import Role, User

__all__ = ["InsightText", "PersonalFeaturePayment", "PaymentDetail", "Proof", "RecordEvent", "FxRate", "SubmitOnce", "ReturnLine", "StockReturn", "ProductionDraft", "ProductionRun", "ProductionUse", "Recipe", "RecipeInput", "ApiToken", "BusinessGoal", "ProductType", "TaxRate", "Announcement", "PlatformSetting", "BlogPost", "NewsSubscriber", "FeaturePayment", "RateHit", "Attendance", "WeeklyReport", "Task", "TaskDone", "Message", "MessageRead", "ProductPhoto", "BusinessAudit", "BusinessAuditPhoto", "OwnerLink", "OwnerTransfer", "WorkReport", "WorkReportFile", "WorkReportForm", "Quote", "BusinessTracker", "PersonalTracker", "Survey", "SurveyResponse", "AuditLog", "TxnCounter", "DownloadCode", "OfflineSession", "RentalItem", "SchemaMark", "BusinessDocument", "PersonalSubscriptionPayment", "LoginCode", "Location", "ShelfLevel", "ShelfName", "ProductLocation", "StockTransfer", "Business", "FinanceSettings", "Notification", "Partner", "PlatformAdmin", "Employee", "Product", "Role", "SalaryPayment", "Sale", "SaleItem", "OrderStep", "SeenMark",
           "StockMovement", "Transaction", "User", "PlatformNotification", "SubscriptionPayment",
           "PersonalAccount", "PersonalGoal", "PersonalJournalEntry", "PersonalLoan", "PersonalNotification",
           "PersonalPasswordReset", "PersonalProfilePhoto", "PersonalProperty", "PersonalPropertyDocument",
           "PersonalSetting", "PersonalTransaction", "PersonalUser"]
