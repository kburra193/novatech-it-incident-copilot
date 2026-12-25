"""Invented reference data for the fictional NovaTech estate."""

OFFICES = [
    "Austin", "Toronto", "Sao Paulo", "London", "Dublin", "Berlin", "Warsaw", "Madrid",
    "Dubai", "Hyderabad", "Bengaluru", "Singapore", "Manila", "Tokyo", "Sydney",
]

FIRST_NAMES = [
    "Aarav", "Alice", "Amara", "Andre", "Anika", "Arjun", "Beatriz", "Bilal", "Camila", "Chen",
    "Clara", "Daniel", "Diego", "Elena", "Emeka", "Farah", "Felix", "Grace", "Hana", "Hugo",
    "Ines", "Isaac", "Jamal", "Jana", "Kai", "Kavya", "Lars", "Leila", "Liam", "Lucia",
    "Mateo", "Mei", "Mikael", "Nadia", "Noah", "Nora", "Omar", "Priya", "Rafael", "Ren",
    "Rosa", "Samir", "Sofia", "Tariq", "Tomas", "Uma", "Viktor", "Wei", "Yara", "Zoe",
]

LAST_NAMES = [
    "Abara", "Ahmed", "Alvarez", "Andersen", "Bailey", "Banerjee", "Barros", "Becker", "Bose",
    "Carter", "Castro", "Cohen", "Cruz", "Dubois", "Eze", "Fischer", "Flores", "Garcia",
    "Gupta", "Haddad", "Hughes", "Ibrahim", "Iyer", "Jensen", "Kaplan", "Kato", "Khan",
    "Kim", "Kowalski", "Larsen", "Lee", "Lopez", "Marin", "Mehta", "Murphy", "Nakamura",
    "Novak", "Okafor", "Park", "Petrov", "Quinn", "Rahman", "Reyes", "Rossi", "Santos",
    "Silva", "Tanaka", "Varga", "Walsh", "Zhang",
]

DEPARTMENTS = [
    "Engineering", "Sales", "Finance", "People", "Marketing", "Legal",
    "Customer Delivery", "Operations",
]

CATEGORIES = [
    ("access", "Access"),
    ("network", "Network"),
    ("application", "Application error"),
    ("endpoint", "Endpoint"),
    ("database", "Database"),
    ("integration", "Integration"),
]

# name, engineers, description
TEAMS = [
    ("Service Desk", 18, "First-line support and collaboration tools"),
    ("Identity and Access", 8, "Sign-in, directory and permissions"),
    ("Network Operations", 10, "Office, remote and data centre networking"),
    ("Application Support", 14, "Business applications"),
    ("Database Operations", 7, "Managed databases and reporting stores"),
    ("Endpoint Engineering", 10, "Laptops, mobiles and device management"),
    ("Integration Platform", 7, "APIs, messaging and file transfer"),
    ("Platform Operations", 6, "Shared hosting and delivery tooling"),
]

# key, name, kind, tier, category, team
SERVICES = [
    ("sso", "Single Sign-On", "service", 1, "access", "Identity and Access"),
    ("directory", "Corporate Directory", "service", 1, "access", "Identity and Access"),
    ("vpn", "Remote Access VPN", "service", 1, "network", "Network Operations"),
    ("mfa", "Multi-Factor Authentication", "service", 1, "access", "Identity and Access"),
    ("office-network", "Office LAN and Wi-Fi", "service", 2, "network", "Network Operations"),
    ("wan", "Wide Area Network", "service", 1, "network", "Network Operations"),
    ("dns", "DNS and DHCP", "service", 1, "network", "Network Operations"),
    ("email", "Email", "service", 1, "application", "Service Desk"),
    ("chat", "Team Chat and Meetings", "service", 2, "application", "Service Desk"),
    ("help-portal", "Employee Help Portal", "application", 3, "application", "Service Desk"),
    ("printing", "Office Printing", "service", 3, "endpoint", "Service Desk"),
    ("crm", "Customer CRM", "application", 1, "application", "Application Support"),
    ("erp", "Finance ERP", "application", 1, "application", "Application Support"),
    ("hr-suite", "People Suite", "application", 2, "application", "Application Support"),
    ("timesheets", "Time and Expenses", "application", 2, "application", "Application Support"),
    ("project-hub", "Project Delivery Hub", "application", 2, "application", "Application Support"),
    ("orders-db", "Orders Database", "service", 1, "database", "Database Operations"),
    ("finance-db", "Finance Database", "service", 1, "database", "Database Operations"),
    ("warehouse", "Reporting Warehouse", "service", 2, "database", "Database Operations"),
    ("doc-db", "Document Store", "service", 3, "database", "Database Operations"),
    ("laptops", "Managed Laptops", "service", 2, "endpoint", "Endpoint Engineering"),
    ("mobiles", "Managed Mobile Devices", "service", 3, "endpoint", "Endpoint Engineering"),
    ("patching", "Software Deployment", "service", 2, "endpoint", "Endpoint Engineering"),
    ("virtual-desktop", "Virtual Desktop", "service", 2, "endpoint", "Endpoint Engineering"),
    ("api-gateway", "API Gateway", "service", 1, "integration", "Integration Platform"),
    ("message-bus", "Message Bus", "service", 1, "integration", "Integration Platform"),
    ("file-transfer", "Partner File Transfer", "service", 2, "integration", "Integration Platform"),
    ("billing-feed", "Billing Feed", "application", 2, "integration", "Integration Platform"),
    ("build-pipeline", "Build and Release Pipeline", "service", 2, "application", "Platform Operations"),
    ("app-hosting", "Application Hosting", "service", 1, "application", "Platform Operations"),
]

DEPENDENCIES = {
    "sso": ["directory", "mfa", "dns"],
    "vpn": ["sso", "dns", "wan"],
    "email": ["sso", "dns"],
    "chat": ["sso", "wan"],
    "help-portal": ["sso", "app-hosting"],
    "printing": ["office-network"],
    "crm": ["sso", "orders-db", "api-gateway", "app-hosting"],
    "erp": ["sso", "finance-db", "app-hosting"],
    "hr-suite": ["sso", "doc-db"],
    "timesheets": ["sso", "finance-db"],
    "project-hub": ["sso", "doc-db", "app-hosting"],
    "warehouse": ["orders-db", "finance-db"],
    "virtual-desktop": ["sso", "vpn"],
    "billing-feed": ["message-bus", "finance-db", "file-transfer"],
    "api-gateway": ["dns", "app-hosting"],
    "message-bus": ["app-hosting"],
}

# category -> list of (key, symptom, root cause, resolution). "{service}" is substituted.
SCENARIOS = {
    "access": [
        ("locked-account", "Account locked when signing in to {service}", "A saved old password on a second device triggered the lockout policy", "Unlocked the account and cleared the stored credential on the device"),
        ("mfa-reset", "Verification prompt never arrives for {service}", "Authenticator registration was lost after a phone replacement", "Verified identity and re-registered the authenticator"),
        ("missing-group", "Permission denied opening {service}", "Role group was not assigned during a department move", "Requested owner approval and added the correct role group"),
        ("expired-cert", "Certificate warning blocks sign-in to {service}", "A signing certificate had expired", "Rotated the certificate and updated the federation metadata"),
        ("sync-delay", "New starter cannot sign in to {service}", "Directory synchronisation job had stalled", "Cleared the stuck object and completed a synchronisation cycle"),
        ("session-loop", "Endless sign-in redirect on {service}", "Clock drift caused tokens to be rejected", "Corrected the time source and ended stale sessions"),
        ("licence-gap", "No licence message shown in {service}", "Licence pool was exhausted", "Reclaimed unused licences and reassigned one"),
        ("password-policy", "Password change rejected by {service}", "Client applied an outdated password policy", "Refreshed the policy and reset the password"),
        ("offboard-error", "Shared resource in {service} lost its owner", "Ownership was not transferred during offboarding", "Assigned a new owner with manager approval"),
        ("api-token", "Automation can no longer authenticate to {service}", "A service token reached its expiry date", "Issued a replacement token through the secrets process"),
    ],
    "network": [
        ("dns-record", "Name resolution fails for {service}", "A DNS record pointed to a retired address", "Corrected the record and flushed resolver caches"),
        ("dhcp-exhausted", "Devices get no address on {service}", "The address scope was exhausted", "Extended the scope and shortened lease duration"),
        ("wifi-roaming", "Frequent disconnects on {service}", "Access point firmware mishandled roaming", "Applied the vendor firmware update in the change window"),
        ("vpn-capacity", "Slow or dropped connections through {service}", "Concentrator reached its session limit", "Rebalanced sessions and raised capacity"),
        ("firewall-rule", "Traffic to {service} is blocked", "A recent firewall change omitted a required port", "Added the rule through an approved change"),
        ("isp-outage", "Site cannot reach {service}", "Primary carrier circuit failed", "Failed over to the backup circuit and raised a carrier case"),
        ("switch-port", "Desk connections to {service} are down", "A switch port was disabled after errors", "Replaced the patch cable and re-enabled the port"),
        ("routing-flap", "Intermittent packet loss affecting {service}", "A route was flapping between two links", "Adjusted route preference and replaced a faulty optic"),
        ("proxy-pac", "Web access to {service} fails from some offices", "Proxy auto-configuration file was stale", "Published the corrected configuration file"),
        ("mtu-mismatch", "Large transfers over {service} hang", "Packet size mismatch on a tunnel", "Set a consistent packet size on both ends"),
    ],
    "application": [
        ("memory-leak", "{service} becomes slow and returns errors", "A memory leak in a recent release exhausted the workers", "Rolled back the release through the change process"),
        ("config-drift", "{service} shows an unexpected error page", "A configuration value differed between nodes", "Restored the approved configuration on all nodes"),
        ("null-reference", "Saving a record in {service} fails", "Unhandled empty field in the save path", "Applied a data correction and raised a defect for the code fix"),
        ("disk-full", "{service} stops accepting uploads", "Log growth filled the data volume", "Freed space and corrected log rotation"),
        ("queue-backlog", "Actions in {service} are delayed", "A background worker had stopped consuming its queue", "Recovered the worker and drained the backlog"),
        ("third-party", "Feature in {service} times out", "An external provider was degraded", "Enabled the fallback path until the provider recovered"),
        ("cache-stale", "{service} displays out-of-date information", "Cache entries were not invalidated after an update", "Cleared the affected cache keys and fixed the expiry"),
        ("cert-chain", "Client rejects the connection to {service}", "An intermediate certificate was missing", "Installed the full certificate chain"),
        ("feature-flag", "Button missing or disabled in {service}", "A feature flag was switched off for the user group", "Corrected the flag targeting"),
        ("pool-exhaustion", "{service} requests fail under load", "Connection pool limit was too low for peak traffic", "Raised the pool limit after capacity review"),
    ],
    "endpoint": [
        ("slow-boot", "Device is very slow after starting with {service}", "A startup agent was stuck in a repair loop", "Repaired the agent installation"),
        ("patch-failure", "Update fails repeatedly on {service}", "Corrupted update cache", "Reset the update cache and reinstalled"),
        ("disk-encryption", "Recovery key requested on {service}", "A firmware change triggered encryption recovery", "Verified identity and supplied the recovery key"),
        ("driver-crash", "Device restarts unexpectedly using {service}", "Faulty display driver version", "Deployed the previous stable driver"),
        ("battery", "Battery drains quickly on {service}", "Battery had degraded past its service life", "Arranged a hardware replacement"),
        ("docking", "External screens not detected on {service}", "Docking station firmware was outdated", "Updated the dock firmware"),
        ("profile-corrupt", "Settings reset at every sign-in on {service}", "User profile was corrupted", "Rebuilt the profile and restored data"),
        ("mail-client", "Mail client will not sync on {service}", "Local mail cache was damaged", "Recreated the local cache"),
        ("antivirus-block", "Approved tool is blocked on {service}", "Security rule flagged a new version", "Security team reviewed and allow-listed the signed version"),
        ("queue-stuck", "Jobs stay queued on {service}", "Spooler held a corrupted job", "Cleared the job and recovered the spooler"),
    ],
    "database": [
        ("blocking", "Transactions time out against {service}", "A long-running report blocked writes", "Ended the blocking session with owner approval and moved the report"),
        ("index-missing", "Queries on {service} became very slow", "A release dropped an index", "Recreated the index in an approved change"),
        ("storage-limit", "{service} rejects new writes", "Storage reached its configured limit", "Extended storage and archived old data"),
        ("replica-lag", "Stale results read from {service}", "Replica fell behind during a bulk load", "Throttled the load until the replica caught up"),
        ("failed-backup", "Backup alert raised for {service}", "Backup target credentials had rotated", "Updated the credential reference and reran the backup"),
        ("deadlock", "Intermittent deadlock errors from {service}", "Two jobs updated tables in opposite order", "Reordered the job schedule and raised a code fix"),
        ("stats-stale", "Query plan regression on {service}", "Optimiser statistics were out of date", "Refreshed statistics"),
        ("connection-limit", "New connections refused by {service}", "An application leaked connections", "Recycled the leaking application pool and raised a defect"),
        ("collation", "Characters corrupted in records from {service}", "Import used the wrong encoding", "Reloaded the affected rows with the correct encoding"),
        ("job-failed", "Scheduled load into {service} failed", "Source schema added a column", "Updated the load mapping and reran the job"),
    ],
    "integration": [
        ("auth-expired", "Calls through {service} return unauthorised", "Client credential had expired", "Rotated the credential through the secrets process"),
        ("schema-change", "Messages rejected by {service}", "A producer changed the payload format", "Added a compatible mapping and replayed rejected messages"),
        ("rate-limit", "Partner requests to {service} are throttled", "A retry storm exceeded the rate limit", "Added backoff to the caller and raised the limit temporarily"),
        ("dead-letter", "Records missing downstream of {service}", "Messages accumulated in the dead-letter queue", "Corrected the consumer and replayed the messages"),
        ("timeout", "Gateway timeouts reported from {service}", "A downstream system responded too slowly", "Tuned timeouts and escalated to the downstream owner"),
        ("file-late", "Expected file did not arrive through {service}", "Partner job ran late", "Coordinated a resend and processed the file"),
        ("duplicate-events", "Duplicate entries created via {service}", "Retries were not idempotent", "Removed duplicates and added an idempotency check"),
        ("tls-version", "Handshake failure connecting to {service}", "Partner disabled an older protocol version", "Updated the client to a supported protocol"),
        ("dns-cutover", "Endpoint unreachable through {service}", "Integration still used the old host name", "Updated the endpoint configuration"),
        ("disk-pressure", "Delivery stalls on {service}", "Broker disk crossed its high-water mark", "Expanded disk and purged expired data"),
    ],
}

THIN_NOTES = ["Fixed.", "Resolved, user confirmed.", "Working now.", "Done."]
