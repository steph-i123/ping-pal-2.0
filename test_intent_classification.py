#!/usr/bin/env python3
"""
Test script to analyze intent classification and knowledge base integration
Tests various user messages to ensure proper intent detection and command suggestions
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from modules.intent_classifier import IntentClassifier
from modules.knowledge_base import KnowledgeBase

# Test cases covering all 24 issues with different phrasings
TEST_CASES = [
    # Performance & Startup Issues
    ("computer is slow", "fix"),
    ("my computer is running slow", "fix"),
    ("check if my computer is slow", "diagnostic"),
    ("why is my computer slow", "diagnostic"),
    ("fix my slow computer", "fix"),
    ("computer won't turn on", "fix"),
    ("my computer won't start", "fix"),
    ("check if my computer can turn on", "diagnostic"),
    ("freezing or crashing", "fix"),
    ("my computer keeps freezing", "fix"),
    ("test if my computer is overheating", "diagnostic"),
    
    # Internet & Network Problems
    ("no internet connection", "fix"),
    ("check my internet connection", "diagnostic"),
    ("fix my internet", "fix"),
    ("test my internet speed", "diagnostic"),
    ("wifi connected but no internet", "fix"),
    ("check why wifi isn't working", "diagnostic"),
    ("vpn not connecting", "fix"),
    ("test my vpn connection", "diagnostic"),
    
    # Login & Account Issues
    ("forgot password", "fix"),
    ("check my account status", "diagnostic"),
    ("can't log into email", "fix"),
    ("verify my email login", "diagnostic"),
    
    # Email Problems
    ("not receiving emails", "fix"),
    ("check if emails are coming in", "diagnostic"),
    ("emails stuck in outbox", "fix"),
    ("test my email connection", "diagnostic"),
    
    # Printer Issues
    ("printer not printing", "fix"),
    ("check printer status", "diagnostic"),
    ("paper jams", "fix"),
    ("verify printer is working", "diagnostic"),
    
    # Software & Application Problems
    ("application won't open", "fix"),
    ("check if app is installed", "diagnostic"),
    ("software crashing", "fix"),
    ("test if software is working", "diagnostic"),
    ("can't install software", "fix"),
    ("check my admin rights", "diagnostic"),
    
    # Hardware Issues
    ("keyboard or mouse not working", "fix"),
    ("check if keyboard is detected", "diagnostic"),
    ("monitor says no signal", "fix"),
    ("test display connection", "diagnostic"),
    ("overheating", "fix"),
    ("check system temperature", "diagnostic"),
    
    # Security Issues
    ("virus or pop-ups", "fix"),
    ("check for malware", "diagnostic"),
    ("phishing emails", "fix"),
    ("verify email security", "diagnostic"),
    
    # File & Storage Problems
    ("files missing", "fix"),
    ("check if files exist", "diagnostic"),
    ("disk full", "fix"),
    ("check disk space", "diagnostic"),
    
    # Work-From-Home Issues
    ("webcam or microphone not working", "fix"),
    ("check camera permissions", "diagnostic"),
    ("can't join meetings", "fix"),
    ("test zoom connection", "diagnostic"),
    
    # Edge cases
    ("help", "fix"),  # Default to fix
    ("", "fix"),  # Empty message
    ("what's wrong with my computer", "fix"),
    ("is everything okay", "diagnostic"),
    ("make it work", "fix"),
    ("show me the status", "diagnostic"),
]

def test_intent_classification():
    """Test intent classification with various user messages"""
    print("=" * 80)
    print("INTENT CLASSIFICATION TEST RESULTS")
    print("=" * 80)
    print()
    
    correct = 0
    incorrect = 0
    results = []
    
    for user_message, expected_intent in TEST_CASES:
        result = IntentClassifier.classify_intent(user_message)
        predicted_intent = result['intent_type']
        confidence = result['confidence']
        
        is_correct = predicted_intent == expected_intent
        if is_correct:
            correct += 1
        else:
            incorrect += 1
        
        status = "✅" if is_correct else "❌"
        results.append({
            'message': user_message,
            'expected': expected_intent,
            'predicted': predicted_intent,
            'confidence': confidence,
            'correct': is_correct,
            'reasoning': result.get('reasoning', '')
        })
        
        print(f"{status} Message: '{user_message}'")
        print(f"   Expected: {expected_intent}, Predicted: {predicted_intent} (confidence: {confidence})")
        if not is_correct:
            print(f"   ⚠️  MISMATCH!")
        print()
    
    print("=" * 80)
    print(f"SUMMARY: {correct}/{len(TEST_CASES)} correct ({100*correct/len(TEST_CASES):.1f}%)")
    print(f"         {incorrect} incorrect")
    print("=" * 80)
    print()
    
    # Show incorrect predictions
    if incorrect > 0:
        print("INCORRECT PREDICTIONS:")
        print("-" * 80)
        for r in results:
            if not r['correct']:
                print(f"Message: '{r['message']}'")
                print(f"  Expected: {r['expected']}, Got: {r['predicted']}")
                print(f"  Reasoning: {r['reasoning']}")
                print()
    
    return results

def test_knowledge_base_matching():
    """Test knowledge base matching for all 24 issues"""
    print("=" * 80)
    print("KNOWLEDGE BASE MATCHING TEST")
    print("=" * 80)
    print()
    
    # Test messages for each of the 24 issues
    test_messages = [
        "computer is slow",
        "computer won't turn on",
        "freezing or crashing",
        "no internet connection",
        "wifi connected but no internet",
        "vpn not connecting",
        "forgot password",
        "can't log into email",
        "not receiving emails",
        "emails stuck in outbox",
        "printer not printing",
        "paper jams",
        "application won't open",
        "software crashing",
        "can't install software",
        "keyboard or mouse not working",
        "monitor says no signal",
        "overheating",
        "virus or pop-ups",
        "phishing emails",
        "files missing",
        "disk full",
        "webcam or microphone not working",
        "can't join meetings",
    ]
    
    for message in test_messages:
        matches = KnowledgeBase.find_similar_issues(message)
        print(f"Message: '{message}'")
        if matches:
            top_match = matches[0]
            print(f"  ✅ Top match: '{top_match['issue']}' (confidence: {top_match['confidence']:.2f})")
            print(f"     Category: {top_match['category']}")
            print(f"     Explanation: {top_match['simple_explanation']}")
            
            # Test command retrieval for different OS and intents
            for os_type in ['windows', 'darwin', 'linux']:
                for intent in ['diagnostic', 'fix']:
                    commands = KnowledgeBase.get_commands_for_issue(top_match['issue'], os_type, intent)
                    if commands:
                        print(f"     {os_type.upper()} {intent.upper()}: {len(commands)} commands available")
        else:
            print(f"  ❌ No matches found")
        print()

def test_command_completeness():
    """Test that all 24 issues have commands for all OS types and intents"""
    print("=" * 80)
    print("COMMAND COMPLETENESS TEST")
    print("=" * 80)
    print()
    
    issues = KnowledgeBase.ISSUES
    os_types = ['windows', 'darwin', 'linux']
    intents = ['diagnostic', 'fix']
    
    missing = []
    total_checks = 0
    passed_checks = 0
    
    for issue_key, issue_info in issues.items():
        print(f"Issue: '{issue_key}'")
        for os_type in os_types:
            for intent in intents:
                total_checks += 1
                commands = KnowledgeBase.get_commands_for_issue(issue_key, os_type, intent)
                if commands:
                    passed_checks += 1
                    print(f"  ✅ {os_type.upper()} {intent.upper()}: {len(commands)} commands")
                else:
                    missing.append({
                        'issue': issue_key,
                        'os': os_type,
                        'intent': intent
                    })
                    print(f"  ❌ {os_type.upper()} {intent.upper()}: NO COMMANDS")
        print()
    
    print("=" * 80)
    print(f"SUMMARY: {passed_checks}/{total_checks} checks passed ({100*passed_checks/total_checks:.1f}%)")
    if missing:
        print(f"\nMISSING COMMANDS:")
        for m in missing:
            print(f"  - {m['issue']} ({m['os']}, {m['intent']})")
    print("=" * 80)

if __name__ == "__main__":
    print("\n" + "=" * 80)
    print("PINGPAL KNOWLEDGE BASE & INTENT CLASSIFICATION ANALYSIS")
    print("=" * 80)
    print()
    
    # Run tests
    intent_results = test_intent_classification()
    print("\n")
    test_knowledge_base_matching()
    print("\n")
    test_command_completeness()
    
    print("\n" + "=" * 80)
    print("ANALYSIS COMPLETE")
    print("=" * 80)






