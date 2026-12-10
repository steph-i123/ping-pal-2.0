"""
Summary Generator - Creates user-friendly explanations of fixes
Translates technical actions into plain language that anyone can understand
"""
import logging
from typing import Dict, List

logger = logging.getLogger(__name__)

class SummaryGenerator:
    """
    Generates user-friendly summaries of technical fixes.
    Explains what was done, why, and what the commands mean in plain language.
    """
    
    # Command explanations in plain language
    COMMAND_EXPLANATIONS = {
        # Network commands
        'dscacheutil': "Cleared your computer's address book for websites (DNS cache). Think of it like clearing your phone's contact list so it looks up fresh numbers.",
        'killall -HUP mDNSResponder': "Restarted the service that helps your computer find other devices on your network. Like restarting a phone's Bluetooth.",
        'ifconfig': "Checked your network connection settings. Like checking if your Wi-Fi is turned on and connected.",
        'ipconfig /flushdns': "Cleared your computer's website address book (DNS cache). This helps fix connection problems.",
        'netsh winsock reset': "Reset your network connection software. Like restarting your router, but for your computer's network settings.",
        'ping': "Tested if your computer can reach the internet. Like calling someone to see if your phone works.",
        
        # Performance commands
        'purge': "Freed up memory that was being held by closed programs. Like clearing your desk of old papers.",
        'killall': "Closed a program that was using too much of your computer's resources. Like closing apps on your phone to make it faster.",
        'rm -rf ~/Library/Caches': "Cleared temporary files that apps store to speed things up. Like clearing your browser's cache.",
        'taskkill': "Closed a program that was causing problems. Like force-quitting an app on your phone.",
        'cleanmgr': "Cleaned up temporary files and freed up space. Like emptying your recycling bin.",
        'defrag': "Organized files on your hard drive to make them load faster. Like organizing a messy filing cabinet.",
        
        # Storage commands
        'rm -rf ~/.Trash': "Emptied your trash folder. Like taking out the garbage.",
        'apt clean': "Cleaned up leftover files from software installations. Like cleaning up after cooking.",
        'journalctl --vacuum': "Deleted old system logs to free up space. Like deleting old text messages.",
        
        # System commands
        'systemctl restart': "Restarted a system service. Like restarting an app on your phone.",
        'sudo': "Used administrator privileges. Like entering your password to install software.",
    }
    
    # Issue type explanations
    ISSUE_EXPLANATIONS = {
        'network': {
            'simple': "Your internet connection wasn't working properly.",
            'common_causes': [
                "Your computer's address book for websites got corrupted",
                "Your network connection needed to be reset",
                "Your Wi-Fi adapter needed to be restarted"
            ]
        },
        'performance': {
            'simple': "Your computer was running slowly.",
            'common_causes': [
                "Too many programs running at once",
                "Not enough free memory (RAM)",
                "Temporary files were taking up space"
            ]
        },
        'storage': {
            'simple': "Your computer was running out of storage space.",
            'common_causes': [
                "Temporary files accumulated over time",
                "Cache files from apps were taking up space",
                "Old files in the trash needed to be deleted"
            ]
        },
        'audio': {
            'simple': "Your sound wasn't working.",
            'common_causes': [
                "The audio service needed to be restarted",
                "Volume was muted or too low",
                "Audio driver needed updating"
            ]
        },
        'display': {
            'simple': "Your screen display had issues.",
            'common_causes': [
                "Display settings needed adjustment",
                "Graphics driver needed updating",
                "Display service needed restarting"
            ]
        }
    }
    
    @staticmethod
    def generate_fix_summary(
        issue_category: str,
        commands_executed: List[Dict],
        execution_results: List[Dict],
        root_causes: List[str] = None
    ) -> Dict:
        """
        Generate a user-friendly summary of what was fixed.
        
        Returns:
            {
                'title': str,
                'what_was_wrong': str,
                'what_we_did': str,
                'commands_explained': List[Dict],
                'result': str,
                'prevention_tips': List[str]
            }
        """
        
        # Determine if fix was successful
        all_successful = all(
            r.get('result', {}).get('success', False) 
            for r in execution_results
        )
        
        # Get issue explanation
        issue_info = SummaryGenerator.ISSUE_EXPLANATIONS.get(
            issue_category, 
            {
                'simple': "We found and fixed an issue with your computer.",
                'common_causes': ["The system needed some adjustments"]
            }
        )
        
        # Generate title
        if all_successful:
            title = f"✅ Fixed: {issue_info['simple'].title()}"
        else:
            title = f"⚠️ Partially Fixed: {issue_info['simple'].title()}"
        
        # What was wrong
        what_was_wrong = SummaryGenerator._explain_what_was_wrong(
            issue_category, 
            root_causes or issue_info.get('common_causes', [])
        )
        
        # What we did
        what_we_did = SummaryGenerator._explain_what_we_did(commands_executed, execution_results)
        
        # Explain commands
        commands_explained = SummaryGenerator._explain_commands(commands_executed)
        
        # Result
        if all_successful:
            result = f"Your {issue_category} issue has been resolved! The commands completed successfully."
        else:
            successful_count = sum(
                1 for r in execution_results 
                if r.get('result', {}).get('success', False)
            )
            result = f"Partially fixed: {successful_count} out of {len(execution_results)} commands succeeded. You may need to try additional steps."
        
        # Prevention tips
        prevention_tips = SummaryGenerator._get_prevention_tips(issue_category)
        
        return {
            'title': title,
            'what_was_wrong': what_was_wrong,
            'what_we_did': what_we_did,
            'commands_explained': commands_explained,
            'result': result,
            'prevention_tips': prevention_tips,
            'success': all_successful
        }
    
    @staticmethod
    def _explain_what_was_wrong(issue_category: str, root_causes: List[str]) -> str:
        """Explain what was wrong in simple terms"""
        
        issue_info = SummaryGenerator.ISSUE_EXPLANATIONS.get(issue_category, {})
        simple_explanation = issue_info.get('simple', 'There was an issue with your computer.')
        
        if root_causes and len(root_causes) > 0:
            cause = root_causes[0]  # Use most likely cause
            return f"{simple_explanation} The most likely cause was: {cause.lower()}."
        else:
            return simple_explanation
    
    @staticmethod
    def _explain_what_we_did(commands_executed: List[Dict], execution_results: List[Dict]) -> str:
        """Explain what actions were taken"""
        
        if not commands_executed:
            return "We analyzed your system to identify the issue."
        
        actions = []
        for cmd, result in zip(commands_executed, execution_results):
            desc = cmd.get('description', '')
            success = result.get('result', {}).get('success', False)
            
            if success:
                # Convert technical description to plain language
                plain_desc = SummaryGenerator._simplify_description(desc)
                actions.append(plain_desc)
        
        if not actions:
            return "We attempted to fix the issue, but encountered some problems."
        
        if len(actions) == 1:
            return f"We {actions[0].lower()}."
        elif len(actions) == 2:
            return f"We {actions[0].lower()} and {actions[1].lower()}."
        else:
            return f"We {', '.join([a.lower() for a in actions[:-1]])}, and {actions[-1].lower()}."
    
    @staticmethod
    def _simplify_description(description: str) -> str:
        """Convert technical description to plain language"""
        
        # Common simplifications
        simplifications = {
            'Clear DNS cache': 'cleared your computer\'s website address book',
            'Reset network interface': 'reset your network connection',
            'Free inactive memory': 'freed up memory',
            'Kill high CPU processes': 'closed programs that were slowing things down',
            'Clear temporary files': 'cleaned up temporary files',
            'Clear application caches': 'cleared app cache files',
            'Restart audio service': 'restarted your sound system',
            'Empty trash': 'emptied your trash folder',
            'Optimize disk': 'organized files on your hard drive',
            'Test internet connectivity': 'tested your internet connection'
        }
        
        for tech_term, plain_term in simplifications.items():
            if tech_term.lower() in description.lower():
                return plain_term
        
        # Default: make it more conversational
        desc_lower = description.lower()
        if 'clear' in desc_lower or 'clean' in desc_lower:
            return 'cleaned up some files'
        elif 'reset' in desc_lower or 'restart' in desc_lower:
            return 'restarted a system service'
        elif 'kill' in desc_lower or 'close' in desc_lower:
            return 'closed a problematic program'
        elif 'test' in desc_lower or 'check' in desc_lower:
            return 'checked your system status'
        else:
            return description.lower()
    
    @staticmethod
    def _explain_commands(commands_executed: List[Dict]) -> List[Dict]:
        """Explain each command in plain language"""
        
        explanations = []
        
        for cmd in commands_executed:
            command = cmd.get('command', '')
            description = cmd.get('description', '')
            
            # Find matching explanation
            explanation = SummaryGenerator._find_command_explanation(command)
            
            if not explanation:
                # Generate explanation from description
                explanation = SummaryGenerator._simplify_description(description)
            
            explanations.append({
                'command': command,
                'technical_description': description,
                'plain_language': explanation,
                'what_it_does': SummaryGenerator._explain_command_purpose(command)
            })
        
        return explanations
    
    @staticmethod
    def _find_command_explanation(command: str) -> str:
        """Find explanation for a specific command"""
        
        command_lower = command.lower()
        
        for cmd_key, explanation in SummaryGenerator.COMMAND_EXPLANATIONS.items():
            if cmd_key.lower() in command_lower:
                return explanation
        
        return None
    
    @staticmethod
    def _explain_command_purpose(command: str) -> str:
        """Explain what a command does in one sentence"""
        
        command_lower = command.lower()
        
        if 'dns' in command_lower or 'cache' in command_lower:
            return "This helps your computer find websites faster by clearing old address information."
        elif 'network' in command_lower or 'ifconfig' in command_lower or 'ipconfig' in command_lower:
            return "This resets your network connection to fix connectivity issues."
        elif 'kill' in command_lower or 'taskkill' in command_lower:
            return "This closes programs that are using too many resources or causing problems."
        elif 'purge' in command_lower or 'memory' in command_lower:
            return "This frees up memory (RAM) so your computer can run faster."
        elif 'cache' in command_lower or 'temp' in command_lower or 'clean' in command_lower:
            return "This removes temporary files that are taking up space and slowing things down."
        elif 'restart' in command_lower or 'reset' in command_lower:
            return "This restarts a system service to fix issues, like restarting an app on your phone."
        elif 'ping' in command_lower:
            return "This tests if your computer can reach the internet, like calling someone to test your phone."
        else:
            return "This command helps fix the issue by adjusting system settings."
    
    @staticmethod
    def _get_prevention_tips(issue_category: str) -> List[str]:
        """Get prevention tips for the issue category"""
        
        tips = {
            'network': [
                "Restart your router monthly to keep it running smoothly",
                "Keep your network drivers updated",
                "Avoid connecting to too many devices at once"
            ],
            'performance': [
                "Close programs you're not using",
                "Restart your computer weekly",
                "Keep your software updated",
                "Don't install too many startup programs"
            ],
            'storage': [
                "Empty your trash regularly",
                "Delete old downloads you don't need",
                "Clear browser cache monthly",
                "Uninstall apps you don't use"
            ],
            'audio': [
                "Keep your audio drivers updated",
                "Check volume settings before troubleshooting",
                "Restart your computer if audio stops working"
            ],
            'display': [
                "Keep your graphics drivers updated",
                "Don't change resolution settings too frequently",
                "Restart your computer if display issues occur"
            ]
        }
        
        return tips.get(issue_category, [
            "Keep your system updated",
            "Restart your computer regularly",
            "Don't install software from untrusted sources"
        ])
    
    @staticmethod
    def format_summary_for_display(summary: Dict) -> str:
        """Format summary as HTML for display"""
        
        html = f"""
        <div style="background: linear-gradient(135deg, rgba(78, 201, 176, 0.1) 0%, rgba(0, 122, 204, 0.1) 100%); 
                    border: 1px solid rgba(78, 201, 176, 0.3); border-radius: 12px; padding: 20px; margin: 15px 0;">
            <h4 style="color: #4ec9b0; margin-bottom: 15px;">{summary['title']}</h4>
            
            <div style="margin-bottom: 15px;">
                <strong style="color: #ffffff;">🔍 What Was Wrong:</strong><br>
                <span style="color: #cccccc;">{summary['what_was_wrong']}</span>
            </div>
            
            <div style="margin-bottom: 15px;">
                <strong style="color: #ffffff;">⚙️ What We Did:</strong><br>
                <span style="color: #cccccc;">{summary['what_we_did']}</span>
            </div>
            
            <div style="margin-bottom: 15px;">
                <strong style="color: #ffffff;">📋 Commands Explained:</strong><br>
        """
        
        for cmd_expl in summary['commands_explained']:
            html += f"""
                <div style="background: rgba(0, 0, 0, 0.2); padding: 10px; margin: 8px 0; border-radius: 6px; border-left: 3px solid #4ec9b0;">
                    <code style="color: #4ec9b0; font-size: 0.9em;">{cmd_expl['command']}</code><br>
                    <span style="color: #cccccc; font-size: 0.9em;">{cmd_expl['plain_language']}</span><br>
                    <small style="color: #888888; font-style: italic;">💡 {cmd_expl['what_it_does']}</small>
                </div>
            """
        
        html += """
            </div>
            
            <div style="margin-bottom: 15px;">
                <strong style="color: #ffffff;">✅ Result:</strong><br>
                <span style="color: #cccccc;">""" + summary['result'] + """</span>
            </div>
            
            <div>
                <strong style="color: #ffffff;">💡 Prevention Tips:</strong><br>
                <ul style="color: #cccccc; margin: 5px 0;">
        """
        
        for tip in summary['prevention_tips']:
            html += f"<li>{tip}</li>"
        
        html += """
                </ul>
            </div>
        </div>
        """
        
        return html





