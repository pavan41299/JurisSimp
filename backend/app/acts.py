"""Short plain-English descriptions of the Acts in the statute data.

Written for this app as a general guide. They have not been checked by a lawyer.
"""
import re

# The page shows them by the year each Act was passed, oldest first.
ACTS: dict[str, dict] = {
    "BNS": {
        "year": 2023,
        "short": "Bharatiya Nyaya Sanhita",
        "about": "India's main list of crimes and punishments since 1 July 2024, such as "
                 "murder, theft, cheating, assault and crimes against women and children. "
                 "It replaced the Indian Penal Code.",
    },
    "BNSS": {
        "year": 2023,
        "short": "Bharatiya Nagarik Suraksha Sanhita",
        "about": "The rules for criminal cases since 1 July 2024: how police register "
                 "complaints, investigate, arrest and search, how bail works, and how trials "
                 "and appeals are run. It replaced the Code of Criminal Procedure.",
    },
    "BSA": {
        "year": 2023,
        "short": "Bharatiya Sakshya Adhiniyam",
        "about": "The rules on evidence since 1 July 2024: what courts can accept as proof, "
                 "including documents, electronic records and witnesses, and who has to prove "
                 "what. It replaced the Indian Evidence Act.",
    },
    "IPC": {
        "year": 1860,
        "short": "Indian Penal Code",
        "about": "India's list of crimes and punishments from 1860. It still applies to "
                 "offences committed before 1 July 2024, and most older judgments cite it. "
                 "The Bharatiya Nyaya Sanhita replaced it.",
    },
    "CrPC": {
        "year": 1973,
        "short": "Code of Criminal Procedure",
        "about": "The step-by-step rules for criminal cases from 1973: FIRs, arrest, bail, "
                 "investigation, trial and appeal. Cases started before 1 July 2024 can still "
                 "follow it. The Bharatiya Nagarik Suraksha Sanhita replaced it.",
    },
    "IEA": {
        "year": 1872,
        "short": "Indian Evidence Act",
        "about": "The rules on evidence from 1872: which facts can be proved, how documents "
                 "and witnesses are treated, and who must prove a fact. The Bharatiya Sakshya "
                 "Adhiniyam replaced it from 1 July 2024.",
    },
    "CPC": {
        "year": 1908,
        "short": "Code of Civil Procedure",
        "about": "The rules for civil cases, such as property, contract and money disputes: "
                 "where to file a suit, how parties are summoned, how decrees are carried out, "
                 "and how appeals work.",
    },
    "HMA": {
        "year": 1955,
        "short": "Hindu Marriage Act",
        "about": "Marriage law for Hindus, Buddhists, Jains and Sikhs: the conditions for a "
                 "valid marriage, and the grounds for divorce, separation, annulment and "
                 "maintenance.",
    },
    "IDA": {
        "year": 1869,
        "short": "Indian Divorce Act",
        "about": "Divorce and related matters for Christians: the grounds for divorce, "
                 "nullity and judicial separation, and orders about alimony and children.",
    },
    "NI": {
        "year": 1881,
        "short": "Negotiable Instruments Act",
        "about": "The law on cheques, promissory notes and bills of exchange. Section 138, "
                 "which makes a bounced cheque an offence, is one of the most used sections in "
                 "Indian courts.",
    },
    "COMPANIES": {
        "year": 2013,
        "short": "Companies Act",
        "about": "How companies are formed and run: directors' duties, shares, accounts and "
                 "audits, shareholder meetings, mergers, and closing a company down.",
    },
    "RTI": {
        "year": 2005,
        "short": "Right to Information Act",
        "about": "Lets any citizen ask a public authority for information. It sets time "
                 "limits for replies, lists what can be withheld, and sets up appeals and "
                 "information commissions.",
    },
    "MVA": {
        "year": 1988,
        "short": "Motor Vehicles Act",
        "about": "Road transport law: driving licences, vehicle registration, permits, "
                 "traffic offences and fines, insurance, and compensation for road accident "
                 "victims.",
    },
    "WILDLIFE": {
        "year": 1972,
        "short": "Wildlife (Protection) Act",
        "about": "Protects wild animals, birds and plants. It bans hunting of listed species, "
                 "controls trade in wildlife, and sets up sanctuaries and national parks.",
    },
    "EPA": {
        "year": 1986,
        "short": "Environment (Protection) Act",
        "about": "Gives the central government power to protect the environment: setting "
                 "pollution standards, controlling hazardous substances, and punishing "
                 "violations.",
    },
    "FCA": {
        "year": 1980,
        "short": "Forest (Conservation) Act",
        "about": "Stops forest land from being used for other purposes, such as mining or "
                 "building, without the central government's approval.",
    },
    "BDA": {
        "year": 2002,
        "short": "Biological Diversity Act",
        "about": "Protects India's plants, animals and traditional knowledge, controls who "
                 "can use biological resources, and makes sure local communities share the "
                 "benefits.",
    },
}


def section_key(section: str) -> tuple:
    """Sort sections as 1, 2, 2A, 10, 100 rather than 1, 10, 100, 2."""
    match = re.match(r"(\d+)(.*)", section)
    if not match:
        return (10**9, section)
    return (int(match.group(1)), match.group(2).lstrip("-").upper())
