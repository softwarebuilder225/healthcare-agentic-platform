"""
Utilities for extracting and processing inline citations from agent responses.

This module provides tools to automatically extract references from text
that contains inline citations in formats like:
- "[1] Source description"
- "According to [FDA Guidance]"
- "As shown in NCT12345678 [3]"
"""
import re
import logging
from typing import List, Tuple

logger = logging.getLogger(__name__)


def extract_inline_citations(text: str) -> Tuple[str, List[str]]:
    """
    Extract inline citations from text and return cleaned text + references list.
    
    Supports two citation formats:
    1. Numeric: [1], [2], [3] - expects reference definitions at end
    2. Named: [FDA Guidance], [NCT12345] - extracts as-is
    
    Args:
        text: Text potentially containing inline citations
        
    Returns:
        Tuple of (cleaned_text, references_list)
        - cleaned_text: Original text (citations remain inline)
        - references_list: Extracted reference descriptions
    
    Example:
        Input: "Based on FDA guidance [1], we should...\n\nReferences:\n[1] FDA Guidance for Oncology (2018)"
        Output: ("Based on FDA guidance [1], we should...", ["FDA Guidance for Oncology (2018)"])
    """
    references = []
    
    # Pattern 1: Look for "References" or "Citations" section at the end
    # Handles multiple formats:
    # - "References:" or "References" or "## References"
    # - Plain citations: [1] Source...
    # - Bold citations: **[1]** Source...
    # - With or without blank lines
    
    # First, find the References section header (flexible matching)
    ref_header_pattern = r'\n\s*(?:#{1,3}\s*)?(?:References?|Citations?|Sources?)(?:\s+and\s+Citations?)?:?\s*\n+'
    header_match = re.search(ref_header_pattern, text, re.IGNORECASE)
    
    if header_match:
        # Get text after the header
        text_after_header = text[header_match.end():]
        
        # Match individual references - handle both plain [1] and bold **[1]** formats
        ref_pattern = r'(?:\*\*\[(\d+)\]\*\*|\[(\d+)\])\s*(.+?)(?=\n(?:\*\*\[|\[)|$)'
        ref_matches = re.finditer(ref_pattern, text_after_header, re.DOTALL)
        
        for ref_match in ref_matches:
            # ref_match.group(1) has the number from **[N]** format
            # ref_match.group(2) has the number from [N] format
            ref_num = ref_match.group(1) or ref_match.group(2)
            ref_text = ref_match.group(3).strip()
            # Clean up any extra whitespace/newlines within the reference
            ref_text = ' '.join(ref_text.split())
            references.append(ref_text)
        
        if references:
            # Remove references section from main text (everything from header onwards)
            cleaned_text = text[:header_match.start()].rstrip()
            
            logger.info(f"Extracted {len(references)} references from text")
            return cleaned_text, references
    
    # Pattern 2: Look for inline named citations like [FDA Guidance 2018]
    # Extract unique citations that look like source descriptions
    named_citation_pattern = r'\[([A-Z][^\]]{10,100})\]'
    named_matches = re.findall(named_citation_pattern, text)
    
    if named_matches:
        # Deduplicate while preserving order
        seen = set()
        for citation in named_matches:
            if citation not in seen:
                # Only include if it looks like a real reference (has keywords)
                if any(keyword in citation.lower() for keyword in [
                    'fda', 'ema', 'ich', 'guidance', 'nct', 'trial', 'study', 
                    'et al', 'journal', 'protocol', 'regulation', 'standard'
                ]):
                    references.append(citation)
                    seen.add(citation)
        
        if references:
            logger.info(f"Extracted {len(references)} named inline citations")
            return text, references
    
    # No citations found
    logger.debug("No inline citations detected in text")
    return text, []


def format_references_for_display(references: List[str]) -> str:
    """
    Format references list for display to user.
    
    Args:
        references: List of reference strings
        
    Returns:
        Formatted string for display
    """
    if not references:
        return ""
    
    formatted = ["**References:**"]
    for i, ref in enumerate(references, 1):
        # Add numbering if not already present
        if ref.startswith(f"[{i}]") or ref.startswith(f"{i}."):
            formatted.append(f"{ref}")
        else:
            formatted.append(f"[{i}] {ref}")
    
    return "\n".join(formatted)


def validate_citation_numbers(text: str, references: List[str]) -> bool:
    """
    Validate that all citation numbers in text have corresponding references.
    
    Args:
        text: Text with inline citations like [1], [2]
        references: List of reference descriptions
        
    Returns:
        True if all citations are valid, False otherwise
    """
    # Find all numeric citations in text
    citation_pattern = r'\[(\d+)\]'
    citations = [int(num) for num in re.findall(citation_pattern, text)]
    
    if not citations:
        return True  # No citations to validate
    
    max_citation = max(citations)
    
    if max_citation > len(references):
        logger.warning(
            f"Citation validation failed: Found citation [{max_citation}] "
            f"but only {len(references)} references provided"
        )
        return False
    
    return True


def extract_nct_numbers(text: str) -> List[str]:
    """
    Extract NCT numbers (clinical trial identifiers) from text.
    
    Args:
        text: Text potentially containing NCT numbers
        
    Returns:
        List of unique NCT numbers found
    """
    nct_pattern = r'\bNCT\d{8}\b'
    nct_numbers = re.findall(nct_pattern, text, re.IGNORECASE)
    
    # Deduplicate while preserving order
    seen = set()
    unique_nct = []
    for nct in nct_numbers:
        nct_upper = nct.upper()
        if nct_upper not in seen:
            unique_nct.append(nct_upper)
            seen.add(nct_upper)
    
    return unique_nct
