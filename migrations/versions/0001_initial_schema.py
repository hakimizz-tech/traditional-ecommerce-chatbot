# Initial schema: chat_session (flow_version, locale), chat_message (redacted payload, flow_version), handoff_ticket, restock_subscription, consent_log, webhook_event.
# NO flow_node or flow_button tables (ADR 0005). Add indexes for owner lookups and created_at retention purges.
