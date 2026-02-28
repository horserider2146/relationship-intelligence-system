"""
Agent 9: Cross-Relationship Graph Agent (CRGA) (Optional but high-value)
Responsibility: Detects patterns across multiple contacts within the same organization.
Identifies "Account-Level" anomalies vs. "Individual" anomalies.
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Dict, List, Optional
from uuid import UUID, uuid4
import structlog

from models.schemas import AnomalyFlag, AnomalyType, Contact

logger = structlog.get_logger(__name__)

class CrossRelationshipGraphAgent:
    """
    CRGA: Looks at the "Graph" of relationships.
    If multiple contacts at the same company go silent, it's a corporate signal.
    """

    def __init__(self):
        self._org_cache: Dict[str, List[UUID]] = {} # org_name -> [contact_ids]
        self.log = logger.bind(agent="CRGA")

    def analyze_graph(
        self, 
        contacts: Dict[UUID, Contact], 
        anomalies: Dict[UUID, List[AnomalyFlag]]
    ) -> List[AnomalyFlag]:
        """
        Detects aggregate signals across an entire organization.
        Returns a list of 'Synthetic' account-level anomalies.
        """
        # Rebuild org cache
        org_map: Dict[str, List[UUID]] = {}
        for c in contacts.values():
            if c.organization:
                org_map.setdefault(c.organization, []).append(c.contact_id)

        account_anomalies: List[AnomalyFlag] = []

        for org_name, contact_ids in org_map.items():
            if len(contact_ids) < 2:
                continue

            # Count anomalies by type across the organization
            type_counts: Dict[AnomalyType, int] = {}
            total_affected = 0
            
            for pid in contact_ids:
                flags = anomalies.get(pid, [])
                if flags:
                    total_affected += 1
                    for f in flags:
                        type_counts[f.anomaly_type] = type_counts.get(f.anomaly_type, 0) + 1

            # Threshold: If 50%+ of contacts in an org have the SAME anomaly type
            for atype, count in type_counts.items():
                if count >= len(contact_ids) * 0.5:
                    self.log.info("account_level_anomaly_detected", 
                                  organization=org_name, 
                                  type=atype.value, 
                                  count=count)
                    
                    # Create a "Synthetic" anomaly flag for the account
                    # We pick one contact_id as a dummy or generate a new one?
                    # For now, we return it to be added to the IRA prompt.
                    account_anomalies.append(AnomalyFlag(
                        contact_id=contact_ids[0], # Dummy CID for the flag
                        anomaly_type=atype,
                        confidence=0.9,
                        z_score=5.0,
                        metric_name="account_level_concurrency",
                        metric_value=float(count),
                        metric_baseline=1.0,
                        causal_hypothesis=f"Corporate-level change detected at {org_name}. Multiple contacts showing {atype.value} simultaneously."
                    ))

        return account_anomalies
