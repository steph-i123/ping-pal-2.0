"""
Fix Orchestrator — unified diagnose → explain → approve → execute → verify → retry → DIY flow.
"""
import json
import logging
import uuid
from typing import Dict, List, Optional

import openai

from config import Config
from modules.command_explainer import CommandExplainer
from modules.command_validator import CommandValidator
from modules.failure_tracker import FailureTracker
from modules.learned_fixes import LearnedFixesStore
from modules.output_analyzer import OutputAnalyzer
from modules.root_cause_analyzer import RootCauseAnalyzer
from modules.summary_generator import SummaryGenerator
from modules.printer_diagnostics import PrinterDiagnostics
from modules.command_translator import CommandTranslator
from modules.fix_planner import FixPlanner

logger = logging.getLogger(__name__)


class FixOrchestrator:
    """
    Orchestrates the full PingPal fix lifecycle:
    1. Diagnose issue and identify root cause
    2. Propose fix with plain-language explanation
    3. Execute after user approval
    4. Verify results
    5. Auto-retry once on failure
    6. Generate DIY steps if retry also fails
    7. Learn from outcomes
    """

    MAX_AUTO_RETRIES = 1

    def __init__(self, system_commands, os_detector, network_tools, user_database=None):
        self.system_commands = system_commands
        self.os_detector = os_detector
        self.network_tools = network_tools
        self.user_database = user_database
        self.command_validator = CommandValidator()
        self.output_analyzer = OutputAnalyzer()
        self.failure_tracker = FailureTracker()
        self.learned_fixes = LearnedFixesStore()
        self.fix_planner = FixPlanner(
            learned_fixes=self.learned_fixes,
            system_commands=system_commands,
        )
        self.command_translator = CommandTranslator(system_commands=system_commands)
        self._active_fixes: Dict[str, Dict] = {}

    def propose_fix(
        self,
        user_message: str,
        commands: List[Dict],
        session_id: str,
        os_type: Optional[str] = None,
    ) -> Dict:
        """Diagnose and prepare a fix proposal — no commands are executed."""
        os_type = os_type or self.os_detector.detect_os()

        # Translate incoming commands to host OS
        if commands:
            self.command_translator = CommandTranslator(
                system_commands=self.system_commands,
                os_key=self.os_detector.system,
            )
            commands = self.command_translator.translate_commands(commands)

        root_cause = RootCauseAnalyzer.analyze_root_cause(user_message, os_type)
        issue_category = root_cause.get('issue_category', 'general')
        root_causes = root_cause.get('root_causes', [])

        learned = self.learned_fixes.find_similar_fixes(user_message, os_type, limit=2)
        if learned and not commands:
            best = learned[0]
            if best['confidence'] >= 0.6:
                self.command_translator = CommandTranslator(
                    system_commands=self.system_commands,
                    os_key=self.os_detector.system,
                )
                commands = self.command_translator.translate_commands(best['commands'])
                logger.info(f"Using learned fix for {issue_category} (confidence={best['confidence']})")

        if not commands and PrinterDiagnostics.is_printer_issue(user_message):
            printer_ctx = PrinterDiagnostics.build_printer_context(user_message, os_type)
            commands = printer_ctx.get('fix_commands', [])
            if printer_ctx.get('likely_causes'):
                root_causes = printer_ctx['likely_causes']
            issue_category = 'printer'
            logger.info(f"Printer issue detected — using {len(commands)} printer fix commands")

        if not commands:
            plan = self.fix_planner.plan_fix(user_message, os_type, intent_type='fix', max_commands=4)
            if plan.get('commands'):
                commands = plan['commands']
                issue_category = plan.get('issue_category', issue_category)
                logger.info(
                    "Fix planner provided %d command(s) for propose_fix (sources: %s)",
                    len(commands), plan.get('sources', [])
                )

        explained_commands = []
        for cmd in commands:
            command = cmd.get('command', '')
            risk = self._assess_risk(command)
            explanation = CommandExplainer.get_explanation(command)
            explained_commands.append({
                'command': command,
                'description': cmd.get('description', explanation.get('title', '')),
                'plain_language': explanation.get('explanation', cmd.get('description', '')),
                'what_it_does': explanation.get('what_it_means', ''),
                'risk_level': risk,
            })

        fix_id = str(uuid.uuid4())[:8]
        self._active_fixes[fix_id] = {
            'session_id': session_id,
            'user_message': user_message,
            'commands': explained_commands,
            'issue_category': issue_category,
            'attempt': 0,
            'os_type': os_type,
        }

        diagnosis_summary = self._build_diagnosis_summary(
            user_message, issue_category, root_causes, explained_commands, learned
        )

        return {
            'fix_id': fix_id,
            'phase': 'awaiting_approval',
            'diagnosis': {
                'issue_category': issue_category,
                'root_causes': root_causes,
                'confidence': root_cause.get('confidence', 'medium'),
                'summary': diagnosis_summary,
            },
            'proposed_commands': explained_commands,
            'learned_fixes_used': len(learned) > 0,
            'requires_approval': True,
            'message': (
                "I've identified the likely cause and prepared a fix. "
                "Review the commands below and click **Approve & Fix** when you're ready."
            ),
        }

    def execute_fix(
        self,
        fix_id: str,
        user_id: Optional[int] = None,
        password: Optional[str] = None,
        approved: bool = False,
    ) -> Dict:
        """Execute an approved fix with auto-retry and DIY fallback."""
        if not approved:
            return {'error': 'User approval required before running commands', 'success': False}

        fix_ctx = self._active_fixes.get(fix_id)
        if not fix_ctx:
            return {'error': 'Fix session expired. Please start a new fix.', 'success': False}

        session_id = fix_ctx['session_id']
        user_message = fix_ctx['user_message']
        commands = fix_ctx['commands']
        issue_category = fix_ctx['issue_category']
        os_type = fix_ctx['os_type']
        attempt = fix_ctx['attempt'] + 1
        fix_ctx['attempt'] = attempt

        if password and session_id and self.os_detector.is_macos():
            self.system_commands.password_manager.set_password(session_id, password)

        execution_results = self._run_commands(commands, session_id)

        if any(r['result'].get('requires_password') for r in execution_results):
            return {
                'success': False,
                'requires_password': True,
                'fix_id': fix_id,
                'phase': 'needs_password',
                'execution_results': execution_results,
            }

        analysis = self._analyze_results(
            user_message, issue_category, execution_results, os_type
        )
        issue_fixed = analysis.get('issue_fixed', False)
        all_cmd_success = all(r['result'].get('success') for r in execution_results)

        if issue_fixed or (all_cmd_success and analysis.get('confidence') != 'low'):
            self._record_success(
                fix_id, user_id, user_message, issue_category,
                commands, execution_results, analysis, attempt
            )
            return self._build_success_response(
                fix_id, execution_results, analysis, attempt
            )

        if attempt <= self.MAX_AUTO_RETRIES:
            retry_commands = analysis.get('retry_commands') or self._generate_retry_commands(
                commands, execution_results, os_type
            )
            if retry_commands:
                fix_ctx['commands'] = retry_commands
                retry_results = self._run_commands(retry_commands, session_id)
                execution_results.extend(retry_results)
                analysis = self._analyze_results(
                    user_message, issue_category, execution_results, os_type
                )
                issue_fixed = analysis.get('issue_fixed', False)
                if issue_fixed:
                    self._record_success(
                        fix_id, user_id, user_message, issue_category,
                        retry_commands, execution_results, analysis, attempt + 1
                    )
                    return self._build_success_response(
                        fix_id, execution_results, analysis, attempt + 1,
                        retried=True
                    )

        diy_steps = self._generate_diy_steps(
            user_message, issue_category, execution_results, os_type
        )
        self._record_failure(
            fix_id, user_id, user_message, issue_category,
            commands, execution_results, attempt
        )
        return {
            'success': False,
            'fix_id': fix_id,
            'phase': 'failed',
            'attempt': attempt,
            'retried': attempt > 1,
            'execution_results': execution_results,
            'analysis': analysis,
            'diy_steps': diy_steps,
            'message': (
                "I tried the fix twice but couldn't fully resolve the issue. "
                "Here are step-by-step instructions you can follow manually."
            ),
        }

    def _run_commands(self, commands: List[Dict], session_id: str) -> List[Dict]:
        results = []
        self.command_translator = CommandTranslator(
            system_commands=self.system_commands,
            os_key=self.os_detector.system,
        )
        translated = self.command_translator.translate_commands(commands)

        for cmd_data in translated:
            command = cmd_data.get('command', '')
            description = cmd_data.get('description', '')

            problematic = self.command_validator.is_problematic_command(
                command, self.os_detector.detect_os()
            )
            if problematic['is_problematic']:
                safer = self.command_validator.suggest_safer_alternatives(
                    command, problematic['reason'], self.os_detector.detect_os()
                )
                if safer:
                    command = safer[0]
                    logger.info(f"Substituted safer command: {command}")

            require_sudo = (
                self.system_commands._requires_sudo(command)
                if self.os_detector.is_macos() else False
            )
            result = self.system_commands.execute_command(
                command, require_sudo=require_sudo, session_id=session_id
            )
            success = result.get('success', False)

            is_network = any(
                nc in command.lower()
                for nc in ['dscacheutil', 'killall', 'ifconfig', 'networksetup',
                           'ipconfig', 'netsh', 'flushdns']
            )
            if is_network and success:
                net = self.output_analyzer.analyze_network_status(
                    command, result.get('output', ''), result.get('error', ''), success
                )
                if net.get('has_internet') and self.network_tools.check_internet_connectivity():
                    result['connectivity_restored'] = True

            if session_id:
                if success:
                    self.failure_tracker.record_success(session_id, command)
                else:
                    self.failure_tracker.record_failure(
                        session_id, command, result.get('error', '')
                    )

            results.append({
                'command': command,
                'description': description,
                'result': result,
            })
        return results

    def _analyze_results(
        self,
        user_message: str,
        issue_category: str,
        execution_results: List[Dict],
        os_type: str,
    ) -> Dict:
        prompt = f"""Analyze command execution results for an IT support fix.

User Issue: {user_message}
Category: {issue_category}
OS: {os_type}

Results:
"""
        for i, er in enumerate(execution_results):
            prompt += f"\n{i+1}. {er['description']}\n   Command: {er['command']}\n"
            prompt += f"   Success: {er['result'].get('success')}\n"
            if er['result'].get('output'):
                prompt += f"   Output: {er['result']['output'][:400]}\n"
            if er['result'].get('error'):
                prompt += f"   Error: {er['result']['error']}\n"
            if er['result'].get('connectivity_restored'):
                prompt += "   CONNECTIVITY RESTORED\n"

        prompt += """
Respond in JSON:
{"issue_fixed": bool, "confidence": "high|medium|low", "summary": "...", 
 "retry_commands": [{"command": "...", "description": "..."}]}
"""
        try:
            if not Config.ALLOW_PAID_PROVIDER:
                raise RuntimeError('paid_cloud_blocked')
            client = openai.OpenAI(api_key=Config.OPENAI_API_KEY)
            response = client.chat.completions.create(
                model=Config.OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": "IT support analyst. Respond with JSON only."},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=400,
                temperature=0.3,
                response_format={"type": "json_object"},
            )
            return json.loads(response.choices[0].message.content.strip())
        except Exception as e:
            logger.error(f"GPT analysis failed: {e}")
            all_ok = all(r['result'].get('success') for r in execution_results)
            return {
                'issue_fixed': all_ok,
                'confidence': 'medium' if all_ok else 'low',
                'summary': 'Commands completed.' if all_ok else 'Some commands failed.',
                'retry_commands': [],
            }

    def _generate_retry_commands(
        self,
        original_commands: List[Dict],
        execution_results: List[Dict],
        os_type: str,
    ) -> List[Dict]:
        retry = []
        for er in execution_results:
            if not er['result'].get('success'):
                alts = self.command_validator.suggest_safer_alternatives(
                    er['command'], er['result'].get('error', ''), os_type
                )
                for alt in alts[:1]:
                    if alt != er['command']:
                        retry.append({
                            'command': alt,
                            'description': f'Alternative approach for: {er["description"]}',
                        })
        return retry

    def _generate_diy_steps(
        self,
        user_message: str,
        issue_category: str,
        execution_results: List[Dict],
        os_type: str,
    ) -> List[str]:
        errors = [
            er['result'].get('error', '')
            for er in execution_results
            if not er['result'].get('success')
        ]
        prompt = f"""The automated fix failed twice. Generate clear DIY steps for a non-technical user.

Issue: {user_message}
Category: {issue_category}
OS: {os_type}
Errors: {'; '.join(errors[:3]) or 'Commands did not resolve the issue'}

Respond in JSON: {{"diy_steps": ["step1", "step2", ...]}} (5-8 actionable steps)
"""
        try:
            if not Config.ALLOW_PAID_PROVIDER:
                raise RuntimeError('paid_cloud_blocked')
            client = openai.OpenAI(api_key=Config.OPENAI_API_KEY)
            response = client.chat.completions.create(
                model=Config.OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": "Friendly IT support. JSON only."},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=500,
                temperature=0.4,
                response_format={"type": "json_object"},
            )
            data = json.loads(response.choices[0].message.content.strip())
            return data.get('diy_steps', self._default_diy_steps(issue_category))
        except Exception as e:
            logger.error(f"DIY generation failed: {e}")
            return self._default_diy_steps(issue_category)

    def _default_diy_steps(self, issue_category: str) -> List[str]:
        return [
            f"Restart your computer — this resolves many {issue_category} issues.",
            "Check for system updates and install any pending updates.",
            "Disconnect and reconnect any related devices (printer, monitor, etc.).",
            "Search for the exact error message online for OS-specific guidance.",
            "If the issue persists, note what you tried and contact IT support.",
        ]

    def _build_diagnosis_summary(
        self,
        user_message: str,
        issue_category: str,
        root_causes: List[str],
        commands: List[Dict],
        learned: List[Dict],
    ) -> str:
        parts = [f"Based on your description, this looks like a **{issue_category}** issue."]
        if root_causes:
            parts.append(f"Most likely cause: {root_causes[0]}")
        if learned:
            parts.append(
                f"I found a similar fix that worked {learned[0]['success_count']} time(s) before."
            )
        parts.append(f"I'll run {len(commands)} command(s) to fix this.")
        return ' '.join(parts)

    def _assess_risk(self, command: str) -> str:
        cmd_lower = command.lower()
        if any(w in cmd_lower for w in ['rm -rf', 'format', 'del /f', 'shutdown', 'reboot']):
            return 'high'
        if any(w in cmd_lower for w in ['sudo', 'kill', 'reset', 'flush']):
            return 'medium'
        return 'low'

    def _build_success_response(
        self,
        fix_id: str,
        execution_results: List[Dict],
        analysis: Dict,
        attempt: int,
        retried: bool = False,
    ) -> Dict:
        fix_ctx = self._active_fixes.get(fix_id, {})
        try:
            summary = SummaryGenerator.generate_fix_summary(
                issue_category=fix_ctx.get('issue_category', 'general'),
                commands_executed=[
                    {'command': r['command'], 'description': r['description']}
                    for r in execution_results
                ],
                execution_results=execution_results,
                root_causes=[],
            )
        except Exception:
            summary = None

        msg = "Great news — the fix worked! Your issue should be resolved."
        if retried:
            msg = "The first attempt didn't fully work, but the retry succeeded!"

        response = {
            'success': True,
            'fix_id': fix_id,
            'phase': 'completed',
            'attempt': attempt,
            'retried': retried,
            'execution_results': execution_results,
            'analysis': analysis,
            'message': msg,
        }
        if summary:
            response['user_friendly_summary'] = summary
            try:
                response['formatted_summary_html'] = (
                    SummaryGenerator.format_summary_for_display(summary)
                )
            except Exception:
                pass
        self._active_fixes.pop(fix_id, None)
        return response

    def _record_success(
        self, fix_id, user_id, user_message, issue_category,
        commands, execution_results, analysis, attempt,
    ):
        self.learned_fixes.record_outcome(
            issue_category, user_message, self.os_detector.detect_os(),
            [{'command': c['command'], 'description': c.get('description', '')} for c in commands],
            success=True,
        )
        if self.user_database and user_id:
            cmds_str = json.dumps([
                {'command': r['command'], 'success': r['result'].get('success')}
                for r in execution_results
            ])
            self.user_database.add_fix_to_history(
                user_id, fix_id, user_message[:500], cmds_str, True
            )

    def _record_failure(
        self, fix_id, user_id, user_message, issue_category,
        commands, execution_results, attempt,
    ):
        self.learned_fixes.record_outcome(
            issue_category, user_message, self.os_detector.detect_os(),
            [{'command': c['command'], 'description': c.get('description', '')} for c in commands],
            success=False,
        )
        if self.user_database and user_id:
            cmds_str = json.dumps([
                {'command': r['command'], 'success': r['result'].get('success')}
                for r in execution_results
            ])
            self.user_database.add_fix_to_history(
                user_id, fix_id, user_message[:500], cmds_str, False
            )
        self._active_fixes.pop(fix_id, None)
