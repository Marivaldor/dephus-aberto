from django.db import migrations

from apps.core.db import enable_context_rls, enable_owner_rls


class Migration(migrations.Migration):
    dependencies = [("policy", "0001_initial")]
    operations = [
        enable_context_rls("policy_actionrequest"),
        enable_context_rls("policy_toolauthorization"),
        enable_owner_rls("policy_policystate"),
    ]
