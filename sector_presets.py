"""Institutional multi-sector due-diligence taxonomy packs. Offline, no network."""
from __future__ import annotations


def _section(section_id: str, name: str, keywords: list[str]) -> dict:
    return {"id": section_id, "name": name, "keywords": list(keywords)}


def _preset(preset_id: str, name: str, sections: list[dict]) -> dict:
    return {
        "id": preset_id,
        "name": name,
        "mode": "primary",
        "sections": sections,
    }


SECTOR_PRESET_ORDER = [
    "saas",
    "real_estate",
    "energy",
    "healthcare",
    "financial_services",
    "manufacturing",
    "retail",
    "construction",
    "agriculture",
    "vc_startup",
    "oil_gas",
    "hospitality",
    "logistics",
    "media",
]


SECTOR_PRESETS = {
    "saas": _preset("saas", "SaaS, Software & Technology", [
        _section("01", "01 Corporate & Governance", [
            "corporate", "governance", "constitution", "articles of association", "asic",
            "asic extract", "cap table", "shareholder register", "shareholder", "board",
            "board minutes", "committee", "minutes", "org chart", "organisation",
            "organization", "certificate of incorporation", "registers",
        ]),
        _section("02", "02 Financials, ARR, MRR & Cohorts", [
            "financial", "financials", "arr", "annual recurring revenue", "mrr",
            "monthly recurring revenue", "cohort", "cohorts", "net revenue retention",
            "nrr", "gross retention", "churn", "cac", "ltv", "magic number",
            "management accounts", "audited financials", "budget", "cashflow",
            "p&l", "balance sheet", "deferred revenue", "billings",
        ]),
        _section("03", "03 Tax", [
            "tax", "tax return", "ato", "gst", "vat", "r&d tax", "research and development",
            "transfer pricing", "tax loss", "franking", "withholding tax", "sales tax",
            "nexus", "permanent establishment",
        ]),
        _section("04", "04 Legal, Commercial & Customer SLAs", [
            "legal", "msa", "master services agreement", "sla", "customer sla",
            "service level agreement", "terms of service", "tos", "customer contract",
            "subscription agreement", "order form", "dpa", "data processing agreement",
            "nda", "reseller agreement", "partner agreement", "commercial contract",
        ]),
        _section("05", "05 Product & Architecture", [
            "product", "architecture", "system architecture", "roadmap", "product roadmap",
            "tech stack", "microservices", "api", "sdk", "platform", "scalability",
            "uptime", "slo", "sli", "multi tenant", "multi-tenant", "infrastructure diagram",
        ]),
        _section("06", "06 Codebase, Open Source & SBOM", [
            "codebase", "source code", "repository", "github", "gitlab", "open source",
            "oss", "sbom", "software bill of materials", "license scan", "licence scan",
            "copyleft", "gpl", "dependency", "dependencies", "third party software",
            "code quality", "technical debt",
        ]),
        _section("07", "07 Security, SOC 2, ISO 27001 & Pen Tests", [
            "security", "soc 2", "soc2", "soc 2 type ii", "soc 2 report", "iso 27001",
            "iso27001", "pen test", "pentest", "penetration test", "penetration testing",
            "vulnerability", "vulnerability scan", "red team", "security audit",
            "incident response", "siem", "zero trust",
        ]),
        _section("08", "08 Data Privacy & GDPR", [
            "privacy", "gdpr", "ccpa", "data privacy", "privacy policy", "privacy notice",
            "data protection", "dpo", "data protection officer", "pia", "dpia",
            "cross border transfer", "scc", "standard contractual clauses", "personal data",
            "cookie policy",
        ]),
        _section("09", "09 IP, Patents & Trademarks", [
            "ip", "intellectual property", "patent", "patents", "trademark", "trademarks",
            "trade mark", "copyright", "trade secret", "ip assignment", "invention assignment",
            "domain name", "brand registration",
        ]),
        _section("10", "10 HR, Engineering & Key Staff", [
            "hr", "human resources", "engineering", "key staff", "key person", "employment",
            "employment contract", "contractor", "esop", "option plan", "org chart",
            "headcount", "attrition", "visa", "background check",
        ]),
        _section("11", "11 Insurance", [
            "insurance", "cyber insurance", "professional indemnity", "pi insurance",
            "d&o", "directors and officers", "policy schedule", "certificate of currency",
            "claims history",
        ]),
        _section("12", "12 Disputes & Litigation", [
            "dispute", "disputes", "litigation", "claim", "claims", "lawsuit", "arbitration",
            "demand letter", "settlement", "injunction", "regulatory investigation",
        ]),
    ]),
    "real_estate": _preset("real_estate", "Real Estate & Property", [
        _section("01", "01 Corporate & SPV", [
            "corporate", "spv", "special purpose vehicle", "trust deed", "unit trust",
            "governance", "constitution", "asic", "cap table", "shareholder", "board",
            "minutes", "bare trust", "nominee",
        ]),
        _section("02", "02 Financials & Operating Statements", [
            "financial", "financials", "operating statement", "operating statements",
            "noi", "net operating income", "management accounts", "budget", "cashflow",
            "p&l", "balance sheet", "outgoings", "recoveries", "service charge",
        ]),
        _section("03", "03 Rent Roll & Tenant Leases", [
            "rent roll", "rentroll", "tenant", "tenants", "tenant lease", "tenant leases",
            "lease schedule", "occupancy", "vacancy", "wale", "passing rent", "market rent",
            "incentive", "lease expiry", "arrears",
        ]),
        _section("04", "04 Property Titles, Deeds & Surveys", [
            "title", "titles", "certificate of title", "deed", "deeds", "survey", "surveys",
            "survey plan", "folio", "lot plan", "easement", "covenant on title",
            "land registry", "torrens",
        ]),
        _section("05", "05 Appraisals & Valuations", [
            "appraisal", "appraisals", "valuation", "valuations", "valuer", "independent valuation",
            "cap rate", "capitalisation rate", "capitalization rate", "discount rate",
            "market value", "as is valuation",
        ]),
        _section("06", "06 Zoning, Planning & Permits", [
            "zoning", "planning", "planning permit", "development approval", "da",
            "town planning", "building permit", "occupancy certificate", "certificate of occupancy",
            "heritage overlay", "planning scheme",
        ]),
        _section("07", "07 Environmental Phase I & II", [
            "phase i", "phase 1", "phase ii", "phase 2", "esa", "environmental site assessment",
            "contamination", "asbestos", "hazmat", "environmental audit", "remediation",
        ]),
        _section("08", "08 Engineering, Capex & Building Reports", [
            "engineering", "capex", "building report", "building condition", "pca",
            "property condition assessment", "structural", "mechanical", "hvac",
            "facade", "dilapidation", "lifecycle", "sinking fund",
        ]),
        _section("09", "09 Property Management & Service Contracts", [
            "property management", "managing agent", "service contract", "service contracts",
            "facilities management", "cleaning contract", "security contract", "lift maintenance",
            "hvac maintenance", "management agreement",
        ]),
        _section("10", "10 Debt, Mortgages & Encumbrances", [
            "debt", "mortgage", "mortgages", "encumbrance", "encumbrances", "loan facility",
            "security deed", "ppsr", "charge", "caveat", "intercreditor", "covenant",
        ]),
        _section("11", "11 Tax & Rates", [
            "tax", "rates", "council rates", "land tax", "stamp duty", "gst", "withholding",
            "rates notice", "assessment notice",
        ]),
        _section("12", "12 Insurance", [
            "insurance", "building insurance", "isr", "industrial special risks",
            "public liability", "certificate of currency", "claims history", "policy schedule",
        ]),
    ]),
    "energy": _preset("energy", "Energy, Renewables & Infrastructure", [
        _section("01", "01 Corporate & SPV", [
            "corporate", "spv", "project company", "governance", "constitution", "asic",
            "shareholder", "board", "minutes", "joint venture", "holdco",
        ]),
        _section("02", "02 Financials & Project Model", [
            "financial", "financials", "project model", "financial model", "base case",
            "sensitivity", "dscr", "llcr", "irr", "npv", "management accounts", "budget",
            "cashflow",
        ]),
        _section("03", "03 Land, Easements & Leases", [
            "land", "easement", "easements", "land lease", "site lease", "option to lease",
            "access agreement", "landholder", "freehold", "crown land", "wayleave",
        ]),
        _section("04", "04 Resource, Wind & Solar Yield Assessments", [
            "yield assessment", "energy yield", "wind resource", "solar resource",
            "wind yield", "solar yield", "p50", "p90", "irradiance", "anemometer",
            "resource assessment", "capacity factor", "bankable yield",
        ]),
        _section("05", "05 Grid Connection & Transmission", [
            "grid connection", "connection agreement", "transmission", "distribution",
            "network", "tnsp", "dnsp", "aemo", "interconnection", "substation",
            "generator performance standard", "gps", "marginal loss factor", "mlf",
        ]),
        _section("06", "06 Power Purchase Agreements & Offtake", [
            "ppa", "power purchase agreement", "power purchase", "offtake", "offtake agreement",
            "cfd", "contract for difference", "merchant", "hedge", "electricity sales",
            "green power", "lgc", "stc",
        ]),
        _section("07", "07 EPC & O&M Contracts", [
            "epc", "epc contract", "engineering procurement construction", "o&m",
            "operations and maintenance", "om contract", "balance of plant", "bop",
            "turbine supply", "module supply", "warranty", "availability guarantee",
        ]),
        _section("08", "08 Environmental, Planning & Regulatory Approvals", [
            "environmental approval", "planning approval", "development approval",
            "eis", "epbc", "permit", "licence", "license", "regulatory approval",
            "generation licence", "generation license", "aer",
        ]),
        _section("09", "09 Project Finance & Debt", [
            "project finance", "debt", "facility agreement", "senior debt", "mezzanine",
            "security trustee", "intercreditor", "hedging", "interest rate swap",
            "conditions precedent", "drawdown",
        ]),
        _section("10", "10 Technical & Engineering Reports", [
            "technical", "engineering", "independent engineer", "ie report", "design report",
            "geotech", "geotechnical", "civil", "electrical design", "scada",
            "commissioning", "performance test",
        ]),
        _section("11", "11 HSE & Insurance", [
            "hse", "health and safety", "safety", "whs", "insurance", "construction all risks",
            "car insurance", "operational insurance", "public liability", "incident",
        ]),
        _section("12", "12 Tax", [
            "tax", "tax ruling", "gst", "stamp duty", "withholding", "thin capitalisation",
            "thin capitalization", "depreciation", "capital allowance",
        ]),
    ]),
    "healthcare": _preset("healthcare", "Healthcare, Pharma & Life Sciences", [
        _section("01", "01 Corporate & Governance", [
            "corporate", "governance", "constitution", "asic", "cap table", "shareholder",
            "board", "minutes", "scientific advisory board", "org chart",
        ]),
        _section("02", "02 Financials", [
            "financial", "financials", "audited financials", "management accounts",
            "budget", "cashflow", "p&l", "balance sheet", "working capital", "grant income",
        ]),
        _section("03", "03 Clinical Trials & R&D", [
            "clinical trial", "clinical trials", "clinical trial protocol", "protocol",
            "investigator brochure", "informed consent", "icf", "cro", "phase i", "phase ii",
            "phase iii", "ind", "cta", "gcp", "good clinical practice", "r&d", "pipeline",
        ]),
        _section("04", "04 Regulatory Filings FDA, TGA & EMA", [
            "fda", "tga", "ema", "regulatory filing", "nda filing", "bla", "510k", "510(k)",
            "pma", "ce mark", "marketing authorisation", "marketing authorization",
            "artg", "orphan designation", "breakthrough",
        ]),
        _section("05", "05 Patents, IP & Licensing", [
            "patent", "patents", "ip", "intellectual property", "licence", "license",
            "in licence", "out licence", "freedom to operate", "fto", "patent family",
            "spc", "exclusivity",
        ]),
        _section("06", "06 GMP, Quality & Manufacturing", [
            "gmp", "good manufacturing practice", "quality", "quality management",
            "batch record", "coa", "certificate of analysis", "manufacturing", "cmo",
            "cdmo", "validation", "deviation", "capa", "release testing",
        ]),
        _section("07", "07 Reimbursement, Payor & Provider Contracts", [
            "reimbursement", "payor", "payer", "provider contract", "pbs", "medicare",
            "formulary", "hta", "health technology assessment", "hospital contract",
            "gp contract", "pricing",
        ]),
        _section("08", "08 Privacy, HIPAA & Data Compliance", [
            "hipaa", "privacy", "phi", "protected health information", "health data",
            "patient data", "gdpr", "data compliance", "baa", "business associate",
            "de-identification", "consent",
        ]),
        _section("09", "09 Commercial & Distribution", [
            "commercial", "distribution", "distributor", "wholesale", "pharmacy",
            "sales force", "kol", "market access", "launch plan", "supply agreement",
        ]),
        _section("10", "10 HR & Medical Staff", [
            "hr", "medical staff", "clinician", "credentialing", "privileging",
            "employment", "contractor", "ahpra", "registration", "roster",
        ]),
        _section("11", "11 Product Liability & Insurance", [
            "product liability", "insurance", "clinical trial insurance", "malpractice",
            "medical indemnity", "certificate of currency", "claims history",
        ]),
        _section("12", "12 Litigation", [
            "litigation", "dispute", "claim", "product claim", "class action",
            "regulatory investigation", "warning letter", "recall litigation",
        ]),
    ]),
    "financial_services": _preset("financial_services", "Financial Services, Banking & Fintech", [
        _section("01", "01 Corporate & Governance", [
            "corporate", "governance", "constitution", "asic", "board", "minutes",
            "fit and proper", "responsible entity", "org chart", "shareholder",
        ]),
        _section("02", "02 Financials & Audit", [
            "financial", "financials", "audit", "audited financials", "management accounts",
            "statutory accounts", "budget", "p&l", "balance sheet", "regulatory capital accounts",
        ]),
        _section("03", "03 Regulatory Licensing AFSL, FCA & SEC", [
            "afsl", "australian financial services licence", "australian financial services license",
            "fca", "sec", "afs licence", "afs license", "authorised representative",
            "authorized representative", "licence conditions", "license conditions",
            "compliance manual", "regulatory licence", "regulatory license",
        ]),
        _section("04", "04 AML/CTF & KYC Compliance", [
            "aml", "ctf", "aml/ctf", "kyc", "know your customer", "cdd", "customer due diligence",
            "austrac", "suspicious matter", "sanctions", "pep", "transaction monitoring",
            "aml program", "ctf program",
        ]),
        _section("05", "05 Capital Adequacy, ICAAP & Treasury", [
            "capital adequacy", "icaap", "treasury", "cet1", "tier 1", "tier 2",
            "liquidity", "lcr", "nsfr", "rwa", "risk weighted assets", "funding plan",
            "alm", "asset liability",
        ]),
        _section("06", "06 Loan Book, AUM & Credit Quality", [
            "loan book", "aum", "assets under management", "credit quality", "npl",
            "non performing", "arrears", "provision", "impairment", "ecl", "lgd", "pd",
            "portfolio", "origination",
        ]),
        _section("07", "07 Risk Management & Internal Audit", [
            "risk management", "internal audit", "risk appetite", "risk register",
            "operational risk", "market risk", "credit risk", "three lines", "control testing",
            "issue log",
        ]),
        _section("08", "08 Banking, Custody & Clearing Partners", [
            "custody", "custodian", "clearing", "clearing partner", "correspondent bank",
            "sponsor bank", "banking partner", "settlement", "nostro", "prime broker",
        ]),
        _section("09", "09 Technology & Cybersecurity", [
            "technology", "cybersecurity", "cyber", "core banking", "api", "iso 27001",
            "soc 2", "pen test", "penetration test", "disaster recovery", "bcp",
        ]),
        _section("10", "10 Customer & Distribution Agreements", [
            "customer agreement", "distribution agreement", "introducer", "broker agreement",
            "white label", "referral", "pds", "product disclosure", "terms and conditions",
        ]),
        _section("11", "11 HR & Responsible Managers", [
            "hr", "responsible manager", "responsible managers", "key person", "employment",
            "remuneration", "fit and proper assessment", "training register",
        ]),
        _section("12", "12 Litigation & Complaints", [
            "litigation", "complaint", "complaints", "afca", "dispute", "edr",
            "external dispute resolution", "breach report", "enforceable undertaking",
        ]),
    ]),
    "manufacturing": _preset("manufacturing", "Manufacturing & Industrials", [
        _section("01", "01 Corporate & Governance", [
            "corporate", "governance", "constitution", "asic", "board", "minutes",
            "shareholder", "org chart",
        ]),
        _section("02", "02 Financials, Costing & BOM", [
            "financial", "financials", "costing", "bom", "bill of materials", "standard cost",
            "variance", "management accounts", "budget", "p&l", "absorption", "contribution",
        ]),
        _section("03", "03 Plant, Machinery & Asset Registers", [
            "plant", "machinery", "asset register", "fixed asset", "equipment register",
            "capex", "maintenance log", "cmms", "oee", "utilisation", "utilization",
        ]),
        _section("04", "04 Supply Chain & Supplier Contracts", [
            "supply chain", "supplier", "suppliers", "supplier contract", "procurement",
            "purchase order", "vendor", "raw material", "single source", "lead time",
        ]),
        _section("05", "05 Customer & Distribution Agreements", [
            "customer agreement", "distribution agreement", "distributor", "oem",
            "supply agreement", "framework agreement", "price list", "rebate",
        ]),
        _section("06", "06 Quality, ISO Certifications & Recalls", [
            "quality", "iso 9001", "iso9001", "iso 14001", "iatf", "certification",
            "recall", "ncr", "non conformance", "ppap", "inspection", "calibration",
        ]),
        _section("07", "07 WHS, OSHA & Safety", [
            "whs", "ohs", "osha", "safety", "incident", "ltifr", "swms", "jsa",
            "hazard", "toolbox", "workers compensation",
        ]),
        _section("08", "08 Environmental & Emissions", [
            "environment", "environmental", "emissions", "epa", "licence", "license",
            "waste", "effluent", "carbon", "scope 1", "scope 2", "spill",
        ]),
        _section("09", "09 Property & Factory Leases", [
            "factory lease", "property lease", "industrial lease", "freehold", "title",
            "site plan", "make good", "outgoings",
        ]),
        _section("10", "10 Inventory & Working Capital", [
            "inventory", "stock", "working capital", "wip inventory", "finished goods",
            "raw materials", "obsolescence", "cycle count", "debtors", "creditors",
        ]),
        _section("11", "11 IP & Patents", [
            "ip", "patent", "patents", "trademark", "trade secret", "know how",
            "process patent", "design registration",
        ]),
        _section("12", "12 HR, Unions & Industrial Relations", [
            "hr", "union", "unions", "industrial relations", "eba", "enterprise agreement",
            "award", "workforce", "roster", "employment",
        ]),
        _section("13", "13 Insurance", [
            "insurance", "product liability", "public liability", "isr", "workers compensation",
            "certificate of currency", "claims history",
        ]),
    ]),
    "retail": _preset("retail", "Retail, Consumer & E-Commerce", [
        _section("01", "01 Corporate & Governance", [
            "corporate", "governance", "constitution", "asic", "board", "minutes",
            "shareholder", "franchise disclosure",
        ]),
        _section("02", "02 Financials & SKU Margins", [
            "financial", "financials", "sku", "sku margin", "sku margins", "gross margin",
            "like for like", "lfl", "same store sales", "management accounts", "budget",
            "p&l", "markdown",
        ]),
        _section("03", "03 Store Leases & Site Performance", [
            "store lease", "retail lease", "site performance", "foot traffic", "sales density",
            "occupancy cost", "make good", "turnover rent", "shopping centre",
        ]),
        _section("04", "04 Brand, Trademarks & IP", [
            "brand", "trademark", "trademarks", "trade mark", "ip", "copyright",
            "brand guidelines", "domain", "trade dress",
        ]),
        _section("05", "05 Supplier, Manufacturing & 3PL Logistics", [
            "supplier", "manufacturing", "3pl", "third party logistics", "logistics",
            "factory audit", "ethical sourcing", "purchase order", "inbound freight",
        ]),
        _section("06", "06 E-Commerce, Marketing & Cohort Analytics", [
            "e-commerce", "ecommerce", "online store", "marketing", "cohort", "cohorts",
            "cac", "roas", "conversion", "shopify", "marketplace", "amazon", "seo",
        ]),
        _section("07", "07 Inventory & Merchandising", [
            "inventory", "merchandising", "stock turn", "aged stock", "planogram",
            "sku range", "replenishment", "shrinkage",
        ]),
        _section("08", "08 Product, Food Safety & Compliance", [
            "product safety", "food safety", "haccp", "recall", "acl", "consumer law",
            "labelling", "labeling", "compliance", "allergen",
        ]),
        _section("09", "09 Customer, Loyalty & Privacy", [
            "customer", "loyalty", "loyalty program", "privacy", "crm", "nps",
            "customer data", "gdpr", "opt in", "unsubscribe",
        ]),
        _section("10", "10 HR & Store Staff", [
            "hr", "store staff", "retail award", "roster", "employment", "casual",
            "payroll", "training",
        ]),
        _section("11", "11 Insurance", [
            "insurance", "public liability", "stock insurance", "business interruption",
            "certificate of currency", "claims history",
        ]),
    ]),
    "construction": _preset("construction", "Construction, Engineering & Contracting", [
        _section("01", "01 Corporate & Governance", [
            "corporate", "governance", "constitution", "asic", "board", "minutes",
            "shareholder", "builder licence holder",
        ]),
        _section("02", "02 Financials & WIP Schedules", [
            "financial", "financials", "wip", "wip schedule", "work in progress",
            "work in progress schedule", "percentage of completion", "over under billing",
            "management accounts", "budget", "p&l", "cashflow",
        ]),
        _section("03", "03 Project Backlog & Tender Pipeline", [
            "backlog", "project backlog", "tender", "tender pipeline", "pipeline",
            "bid", "eoi", "expression of interest", "win rate", "forward workload",
        ]),
        _section("04", "04 Head Contracts, Subcontracts & Variations", [
            "head contract", "subcontract", "subcontracts", "variation", "variations",
            "as4000", "as 4000", "nec", "gc21", "scope of works", "practical completion",
        ]),
        _section("05", "05 Bonding, Bank Guarantees & Retentions", [
            "bonding", "bond", "bank guarantee", "bank guarantees", "retention",
            "retentions", "performance bond", "surety", "security", "dlp retention",
        ]),
        _section("06", "06 Licenses & Accreditations", [
            "licence", "license", "builder licence", "builder license", "accreditation",
            "iso 9001", "federal safety", "ofsc", "qbcc", "vba",
        ]),
        _section("07", "07 WHS, Safety & Incident Logs", [
            "whs", "safety", "incident log", "incident", "notifiable incident", "swms",
            "jsa", "ltifr", "toolbox", "site safety",
        ]),
        _section("08", "08 Plant, Fleet & Equipment Registers", [
            "plant", "fleet", "equipment register", "asset register", "crane", "excavator",
            "hire agreement", "maintenance", "rego",
        ]),
        _section("09", "09 Defects, Warranty, Disputes & Adjudications", [
            "defect", "defects", "warranty", "dispute", "adjudication", "sop",
            "security of payment", "delay claim", "eot", "extension of time", "liquidated damages",
        ]),
        _section("10", "10 HR & Workforce", [
            "hr", "workforce", "labour", "labor", "subcontractor labour", "eba",
            "award", "employment", "roster", "visa",
        ]),
        _section("11", "11 Insurance", [
            "insurance", "contract works", "public liability", "professional indemnity",
            "workers compensation", "certificate of currency", "claims history",
        ]),
    ]),
    "agriculture": _preset("agriculture", "Agriculture, Agribusiness & Water", [
        _section("01", "01 Corporate & Governance", [
            "corporate", "governance", "constitution", "asic", "board", "minutes",
            "shareholder", "trust deed",
        ]),
        _section("02", "02 Financials", [
            "financial", "financials", "management accounts", "budget", "cashflow",
            "p&l", "balance sheet", "gross margin", "cost of production",
        ]),
        _section("03", "03 Land Titles & Pastoral Farm Leases", [
            "land title", "title", "pastoral lease", "farm lease", "agistment",
            "freehold", "crown lease", "property plan", "survey",
        ]),
        _section("04", "04 Water Rights, Licenses & Allocations", [
            "water right", "water rights", "water licence", "water license",
            "water allocation", "water allocation license", "water allocation licence",
            "entitlement", "irrigation", "bore licence", "bore license", "ml allocation",
            "temporary trade", "permanent trade",
        ]),
        _section("05", "05 Crop, Livestock & Yield Records", [
            "crop", "livestock", "yield", "yield records", "harvest", "herd", "flock",
            "nlis", "paddock records", "planting", "agronomy",
        ]),
        _section("06", "06 Offtake, Commodity & Supply Contracts", [
            "offtake", "commodity", "supply contract", "grain contract", "livestock contract",
            "forward contract", "pool", "processor agreement",
        ]),
        _section("07", "07 Biosecurity, Organic & Quality Certifications", [
            "biosecurity", "organic", "organic certification", "quality certification",
            "haccp", "globalgap", "msa", "nlis", "residue", "audit certificate",
        ]),
        _section("08", "08 Plant, Machinery & Infrastructure", [
            "plant", "machinery", "header", "tractor", "irrigation infrastructure",
            "silo", "yards", "asset register", "shed",
        ]),
        _section("09", "09 Environmental, Carbon Credits & Native Title", [
            "environment", "environmental", "carbon credit", "carbon credits", "accu",
            "native title", "ilua", "vegetation", "clearing permit", "reef",
        ]),
        _section("10", "10 HR & Station Staff", [
            "hr", "station staff", "jackaroo", "jillaroo", "employment", "visa",
            "seasonal worker", "payroll", "accommodation",
        ]),
        _section("11", "11 Insurance", [
            "insurance", "crop insurance", "livestock insurance", "public liability",
            "certificate of currency", "claims history",
        ]),
    ]),
    "vc_startup": _preset("vc_startup", "Venture Capital / Startup Fundraising", [
        _section("01", "01 Company Overview & Pitch Deck", [
            "company overview", "pitch deck", "pitch", "investor deck", "teaser",
            "one pager", "executive summary", "information memorandum", "im",
        ]),
        _section("02", "02 Cap Table, SAFE, Convertible Notes & Corporate", [
            "cap table", "safe", "safe note", "safe agreement", "simple agreement for future equity",
            "convertible note", "convertible notes", "corporate", "constitution",
            "shareholder", "asic", "option pool", "fully diluted",
        ]),
        _section("03", "03 Financial Model & Historicals", [
            "financial model", "historicals", "historical financials", "forecast",
            "budget", "runway", "burn", "cashflow", "p&l", "management accounts",
        ]),
        _section("04", "04 KPIs, Traction & Cohort Metrics", [
            "kpi", "kpis", "traction", "cohort", "cohort metrics", "mrr", "arr",
            "retention", "churn", "dau", "mau", "gmv", "pipeline",
        ]),
        _section("05", "05 Product, Roadmap & Tech Stack", [
            "product", "roadmap", "tech stack", "architecture", "mvp", "prototype",
            "demo", "feature list",
        ]),
        _section("06", "06 IP Assignment & Founder Vesting", [
            "ip assignment", "founder vesting", "vesting", "invention assignment",
            "founder agreement", "ip deed", "moral rights",
        ]),
        _section("07", "07 Key Customer & Pilot Agreements", [
            "customer agreement", "pilot agreement", "pilot", "loi", "letter of intent",
            "design partner", "msa", "poc", "proof of concept",
        ]),
        _section("08", "08 Security & Data Privacy", [
            "security", "data privacy", "privacy", "gdpr", "soc 2", "pen test",
            "iso 27001", "dpa",
        ]),
        _section("09", "09 Team, Org & Hiring Plan", [
            "team", "org chart", "hiring plan", "headcount", "founder", "key hire",
            "employment", "advisor", "esop",
        ]),
        _section("10", "10 Legal, Terms & Compliance", [
            "legal", "terms of service", "privacy policy", "compliance", "nda",
            "litigation", "licence", "license",
        ]),
    ]),
    "oil_gas": _preset("oil_gas", "Oil, Gas & Petroleum", [
        _section("01", "01 Corporate & Governance", [
            "corporate", "governance", "constitution", "asic", "board", "minutes",
            "shareholder", "joint venture",
        ]),
        _section("02", "02 Financials, Tax & PRRT", [
            "financial", "financials", "tax", "prrt", "petroleum resource rent tax",
            "royalty", "management accounts", "budget", "cashflow", "p&l",
        ]),
        _section("03", "03 Petroleum Titles, Blocks & JOAs", [
            "petroleum title", "exploration permit", "production licence", "production license",
            "block", "blocks", "joa", "joint operating agreement", "farm in", "farm-in",
            "title schedule", "acreage",
        ]),
        _section("04", "04 Reserves & Resources SPE-PRMS Reports", [
            "spe-prms", "spe prms", "prms", "reserves", "resources", "1p", "2p", "3p",
            "1c", "2c", "3c", "competent person", "reserves report", "cpr",
            "contingent resources", "prospective resources",
        ]),
        _section("05", "05 Subsurface, Geology & Well Logs", [
            "subsurface", "geology", "well log", "well logs", "seismic", "petrophysics",
            "core", "mud log", "formation", "reservoir", "dst",
        ]),
        _section("06", "06 Production, Facilities & Operations", [
            "production", "facilities", "operations", "wellhead", "separator", "flare",
            "uptime", "decline curve", "workover", "artificial lift",
        ]),
        _section("07", "07 Midstream, Pipeline & Gas Sales Agreements", [
            "midstream", "pipeline", "gsa", "gas sales agreement", "gas sales",
            "transportation agreement", "processing agreement", "lng", "offtake",
        ]),
        _section("08", "08 Decommissioning & Rehabilitation Liabilities", [
            "decommissioning", "rehabilitation", "abandonment", "plug and abandon",
            "p&a", "aro", "asset retirement", "make good", "liability estimate",
        ]),
        _section("09", "09 HSE & Environmental Approvals", [
            "hse", "environment", "environmental approval", "safety case", "eis",
            "epbc", "spill", "incident", "permit",
        ]),
        _section("10", "10 Legal & Commercial", [
            "legal", "commercial", "contract", "nda", "dispute", "litigation",
            "marketing agreement", "crude sales",
        ]),
        _section("11", "11 Insurance", [
            "insurance", "control of well", "cow insurance", "public liability",
            "certificate of currency", "claims history",
        ]),
    ]),
    "hospitality": _preset("hospitality", "Hospitality, Tourism & Leisure", [
        _section("01", "01 Corporate & Governance", [
            "corporate", "governance", "constitution", "asic", "board", "minutes",
            "shareholder", "hotel owner",
        ]),
        _section("02", "02 Financials, POS & RevPAR Reports", [
            "financial", "financials", "pos", "revpar", "adr", "occupancy",
            "gop", "goppar", "usali", "management accounts", "budget", "p&l",
        ]),
        _section("03", "03 Venue Leases & Property Titles", [
            "venue lease", "hotel lease", "property title", "title", "lease",
            "freehold", "make good", "outgoings",
        ]),
        _section("04", "04 Liquor, Gaming & Council Licenses", [
            "liquor license", "liquor licence", "liquor", "gaming licence", "gaming license",
            "gaming", "council license", "council licence", "rsa", "late night",
            "place of public entertainment",
        ]),
        _section("05", "05 Franchise & Management Agreements", [
            "franchise", "franchise agreement", "management agreement", "hotel management",
            "hma", "brand standard", "operator agreement",
        ]),
        _section("06", "06 Food Safety & Compliance", [
            "food safety", "haccp", "food licence", "food license", "council inspection",
            "allergen", "hygiene", "temperature log",
        ]),
        _section("07", "07 Supplier & Beverage Contracts", [
            "supplier", "beverage", "beverage contract", "pouring rights", "food supply",
            "linen", "laundry contract",
        ]),
        _section("08", "08 Staffing, Awards & Payroll", [
            "staffing", "award", "hospitality award", "payroll", "roster", "employment",
            "casual", "penalty rates",
        ]),
        _section("09", "09 FF&E & Maintenance", [
            "ff&e", "ffe", "furniture fixtures", "maintenance", "capex", "pip",
            "property improvement", "asset register",
        ]),
        _section("10", "10 Marketing & Booking Channels", [
            "marketing", "booking channel", "ota", "booking.com", "expedia", "gds",
            "direct booking", "loyalty", "channel manager",
        ]),
        _section("11", "11 Insurance", [
            "insurance", "public liability", "liquor liability", "business interruption",
            "certificate of currency", "claims history",
        ]),
    ]),
    "logistics": _preset("logistics", "Transport, Logistics & Supply Chain", [
        _section("01", "01 Corporate & Governance", [
            "corporate", "governance", "constitution", "asic", "board", "minutes",
            "shareholder",
        ]),
        _section("02", "02 Financials", [
            "financial", "financials", "management accounts", "budget", "cashflow",
            "p&l", "balance sheet", "yield", "cost per kilometre", "cost per mile",
        ]),
        _section("03", "03 Fleet, Vessel, Aircraft Registers & Leases", [
            "fleet", "vessel", "aircraft", "fleet register", "vehicle register",
            "truck lease", "aircraft lease", "charter", "rego", "vin",
        ]),
        _section("04", "04 Operator Licenses, Safety & COR Compliance", [
            "operator licence", "operator license", "cor", "chain of responsibility",
            "nhvr", "fatigue", "mass management", "safety management system",
            "dangerous goods", "dg licence", "dg license",
        ]),
        _section("05", "05 Warehouse, Depot & Terminal Leases", [
            "warehouse", "depot", "terminal", "warehouse lease", "depot lease",
            "cross dock", "cold store", "yard",
        ]),
        _section("06", "06 Customer Freight & 3PL Contracts", [
            "freight contract", "3pl", "third party logistics", "customer contract",
            "rate card", "sla", "lane", "volume commitment",
        ]),
        _section("07", "07 Fuel, Maintenance & Telematics", [
            "fuel", "maintenance", "telematics", "gps tracking", "workshop",
            "tyre", "tire", "service schedule", "fuel card",
        ]),
        _section("08", "08 Customs, Trade & Regulatory Compliance", [
            "customs", "trade", "import", "export", "tariff", "broker", "biosecurity",
            "cabotage", "permit", "compliance",
        ]),
        _section("09", "09 HR, Drivers & Contractors", [
            "hr", "driver", "drivers", "contractor", "owner driver", "fatigue",
            "licence", "license", "employment", "roster",
        ]),
        _section("10", "10 Insurance & Claims", [
            "insurance", "claims", "motor fleet", "cargo insurance", "marine cargo",
            "public liability", "certificate of currency", "claims history",
        ]),
    ]),
    "media": _preset("media", "Media, Gaming & Telecoms", [
        _section("01", "01 Corporate & Governance", [
            "corporate", "governance", "constitution", "asic", "board", "minutes",
            "shareholder",
        ]),
        _section("02", "02 Financials", [
            "financial", "financials", "management accounts", "budget", "cashflow",
            "p&l", "balance sheet", "advertising revenue",
        ]),
        _section("03", "03 Content, IP Rights & Licensing", [
            "content", "ip rights", "licensing", "licence", "license", "copyright",
            "format rights", "talent release", "music rights", "sync licence",
            "distribution rights", "windowing",
        ]),
        _section("04", "04 Subscriber, ARPU, Churn & Audience Analytics", [
            "subscriber", "subscribers", "arpu", "churn", "audience", "audience analytics",
            "ratings", "reach", "cpm", "cpc", "dau", "mau", "engagement",
        ]),
        _section("05", "05 Spectrum, Broadcast & Carrier Licenses", [
            "spectrum", "broadcast licence", "broadcast license", "carrier licence",
            "carrier license", "acma", "ofcom", "fcc", "apparatus licence",
            "apparatus license", "mux",
        ]),
        _section("06", "06 Platform, Distribution & Carriage Agreements", [
            "platform agreement", "distribution agreement", "carriage agreement",
            "carriage", "must carry", "retransmission", "app store", "affiliate",
        ]),
        _section("07", "07 Technology, Infrastructure & Security", [
            "technology", "infrastructure", "security", "cdn", "playout", "headend",
            "network", "soc 2", "pen test", "disaster recovery",
        ]),
        _section("08", "08 Ad-Tech, Data Privacy & Compliance", [
            "ad tech", "ad-tech", "adtech", "data privacy", "privacy", "gdpr",
            "cookie", "consent management", "cmp", "programmatic",
        ]),
        _section("09", "09 Regulatory & Classification", [
            "regulatory", "classification", "acma", "ofcom", "content classification",
            "gambling licence", "gambling license", "loot box", "advertising standards",
        ]),
        _section("10", "10 HR & Talent Contracts", [
            "hr", "talent", "talent contract", "presenter", "on air", "employment",
            "contractor", "residuals",
        ]),
        _section("11", "11 Litigation", [
            "litigation", "defamation", "copyright claim", "dispute", "takedown",
            "injunction", "settlement",
        ]),
    ]),
}
