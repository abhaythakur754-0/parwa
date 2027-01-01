"""Database models registry."""

from database.models.core import (  # noqa: F401
    APIKey,
    Agent,
    BackupCode,
    Company,
    CompanySetting,
    EmergencyState,
    MFASecret,
    OAuthAccount,
    PasswordResetToken,
    RefreshToken,
    User,
    UserNotificationPreference,
    VerificationToken,
)
from database.models.core_rate_limit import (  # noqa: F401
    RateLimitEvent,
)
from database.models.phone_otp import (  # noqa: F401
    PhoneOTP,
)
from database.models.api_key_audit import (  # noqa: F401
    APIKeyAuditLog,
)
from database.models.webhook_event import (  # noqa: F401
    WebhookEvent,
)
from database.models.tickets import *  # noqa: F401, F403
from database.models.ai_pipeline import *  # noqa: F401, F403
from database.models.integration import *  # noqa: F401, F403
from database.models.billing import *  # noqa: F401, F403
from database.models.billing_extended import (  # noqa: F401
    ClientRefund,
    PaymentMethod,
    UsageRecord,
    VariantLimit,
    IdempotencyKey,
    WebhookSequence,
    ProrationAudit,
    PaymentFailure,
    PaddleWebhookEvent,
    PaddleReconciliationReport,
    get_variant_limits,
    calculate_overage,
)
from database.models.onboarding import *  # noqa: F401, F403
from database.models.user_details import UserDetails  # noqa: F401
from database.models.analytics import *  # noqa: F401, F403
from database.models.training import *  # noqa: F401, F403
from database.models.approval import *  # noqa: F401, F403
from database.models.remaining import *  # noqa: F401, F403
from database.models.technique import *  # noqa: F401, F403
from database.models.jarvis import (  # noqa: F401
    JarvisSession,
    JarvisMessage,
    JarvisKnowledgeUsed,
    JarvisActionTicket,
)
from database.models.jarvis_cc import (  # noqa: F401
    JarvisAwarenessSnapshot,
    JarvisCommand,
    JarvisProactiveAlert,
)
from database.models.business_email_otp import BusinessEmailOTP  # noqa: F401
from database.models.outbound_email import OutboundEmail  # noqa: F401
from database.models.email_delivery_event import EmailDeliveryEvent  # noqa: F401
from database.models.email_channel import (  # noqa: F401
    EmailThread,
    InboundEmail,
)
from database.models.chat_widget import (  # noqa: F401
    ChatWidgetSession,
    ChatWidgetMessage,
    CannedResponse,
    ChatWidgetConfig,
)
from database.models.sms_channel import (  # noqa: F401
    SMSMessage,
    SMSConversation,
    SMSChannelConfig,
)
from database.models.voice_channel import (  # noqa: F401
    VoiceCall,
    VoiceCallTurn,
    VoiceConversation,
    VoiceChannelConfig,
)
from database.models.provider_config import (  # noqa: F401
    ProviderConfiguration,
)
from database.models.ooo_detection import (  # noqa: F401
    OOODetectionRule,
    OOODetectionLog,
    OOOSenderProfile,
)
from database.models.email_bounces import (  # noqa: F401
    EmailBounce,
    CustomerEmailStatus,
    EmailDeliverabilityAlert,
)
from database.models.activity_log import (  # noqa: F401
    ActivityLog,
    IMPORTANCE_TTL_DAYS,
    CATEGORY_IMPORTANCE_DEFAULTS,
)
from database.models.jarvis_activity import (  # noqa: F401
    JarvisActivityEvent,
)
from database.models.langgraph_dlq import (  # noqa: F401
    LanggraphDLQEntry,
)
from database.models.crm_analysis import (  # noqa: F401
    CRMAnalysisResult,
)
from database.models.superglue_action_safety import (  # noqa: F401
    SuperglueActionSafety,
)
from database.models.qa_score import QAReportCard  # noqa: F401
from database.models.ghostwriter import GhostwriterDraft  # noqa: F401

from database.models.control_room import (  # noqa: F401
    PlatformOperationEvent,
    PlatformOperationRun,
)
