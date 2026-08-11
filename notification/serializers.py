from .v2_serializers import NotificationSerializerV2


# The legacy route now uses the same explicit, privacy-safe allowlist as v2.
NotificationSerializer = NotificationSerializerV2
