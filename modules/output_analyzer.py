"""
Command output analyzer to determine system state from command results
"""
import re
import logging

logger = logging.getLogger(__name__)

class OutputAnalyzer:
    """
    Analyzes command outputs to determine actual system state.
    Can detect if internet is working, if commands succeeded, etc.
    """
    
    # Patterns that indicate successful internet connectivity
    INTERNET_SUCCESS_PATTERNS = [
        r'64 bytes from',
        r'Reply from',
        r'PING.*time=',
        r'packets transmitted.*received',
        r'0% packet loss',
        r'inet ',
        r'status: active',
        r'connected',
        r'UP',
        r'RUNNING'
    ]
    
    # Patterns that indicate failed internet connectivity
    INTERNET_FAILURE_PATTERNS = [
        r'100% packet loss',
        r'Request timeout',
        r'Destination host unreachable',
        r'Network is unreachable',
        r'No route to host',
        r'Name or service not known',
        r'could not resolve',
        r'DOWN',
        r'DISCONNECTED'
    ]
    
    @staticmethod
    def analyze_network_status(command: str, output: str, error: str, success: bool) -> dict:
        """
        Analyze network command output to determine actual connectivity status.
        Returns dict with has_internet, confidence, and evidence.
        """
        combined_output = (output or '') + ' ' + (error or '')
        combined_lower = combined_output.lower()
        
        # Check for success patterns
        success_matches = []
        for pattern in OutputAnalyzer.INTERNET_SUCCESS_PATTERNS:
            if re.search(pattern, combined_output, re.IGNORECASE):
                success_matches.append(pattern)
        
        # Check for failure patterns
        failure_matches = []
        for pattern in OutputAnalyzer.INTERNET_FAILURE_PATTERNS:
            if re.search(pattern, combined_output, re.IGNORECASE):
                failure_matches.append(pattern)
        
        # Determine status
        if success and success_matches and not failure_matches:
            has_internet = True
            confidence = 'high'
            evidence = f"Command succeeded with success indicators: {success_matches[:2]}"
        elif success and not failure_matches:
            # Command succeeded but no clear indicators - assume working
            has_internet = True
            confidence = 'medium'
            evidence = "Command succeeded without errors"
        elif failure_matches:
            has_internet = False
            confidence = 'high'
            evidence = f"Failure indicators found: {failure_matches[:2]}"
        elif not success:
            has_internet = False
            confidence = 'medium'
            evidence = "Command execution failed"
        else:
            # Ambiguous - default to assuming it works if command succeeded
            has_internet = True
            confidence = 'low'
            evidence = "Ambiguous output, defaulting to success"
        
        return {
            'has_internet': has_internet,
            'confidence': confidence,
            'evidence': evidence,
            'success_patterns': success_matches,
            'failure_patterns': failure_matches
        }
    
    @staticmethod
    def analyze_command_success(command: str, output: str, error: str, return_code: int = None) -> dict:
        """
        Analyze if a command actually succeeded based on output, not just return code.
        Returns dict with actually_succeeded, confidence, and reasoning.
        """
        # If there's an error message, likely failed
        if error and len(error.strip()) > 0:
            error_lower = error.lower()
            # Some "errors" are actually warnings
            if not any(warning in error_lower for warning in ['warning', 'note', 'info']):
                return {
                    'actually_succeeded': False,
                    'confidence': 'high',
                    'reasoning': f"Error message present: {error[:100]}"
                }
        
        # Check output for success indicators
        if output:
            output_lower = output.lower()
            # Success indicators
            if any(indicator in output_lower for indicator in ['success', 'ok', 'completed', 'done', 'active', 'running']):
                return {
                    'actually_succeeded': True,
                    'confidence': 'high',
                    'reasoning': "Success indicators found in output"
                }
            # Failure indicators
            if any(indicator in output_lower for indicator in ['error', 'failed', 'cannot', 'unable', 'denied', 'permission']):
                return {
                    'actually_succeeded': False,
                    'confidence': 'high',
                    'reasoning': "Failure indicators found in output"
                }
        
        # Default based on return code if available
        if return_code is not None:
            return {
                'actually_succeeded': return_code == 0,
                'confidence': 'medium',
                'reasoning': f"Based on return code: {return_code}"
            }
        
        # If no clear indicators, assume success if no error
        return {
            'actually_succeeded': not bool(error),
            'confidence': 'low',
            'reasoning': "No clear indicators, defaulting based on error presence"
        }






