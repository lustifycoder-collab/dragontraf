import unittest
from hashlib import sha256
import os
import sys

# Добавляем путь к проекту
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

class TestAdminFunctions(unittest.TestCase):
    def test_password_hashing(self):
        password = "test_password_123"
        expected_hash = sha256(password.encode()).hexdigest()
        self.assertEqual(len(expected_hash), 64)
        self.assertNotEqual(password, expected_hash)

    def test_username_validation(self):
        def is_valid_username(u):
            return len(u) >= 3 and u.isalnum()
        
        self.assertTrue(is_valid_username("admin123"))
        self.assertFalse(is_valid_username("ad"))
        self.assertFalse(is_valid_username("admin!@#"))

    def test_path_validation_logic(self):
        def is_safe_path(base, target):
            return os.path.abspath(target).startswith(os.path.abspath(base))
        
        base_dir = "C:\\Users\\User\\Desktop\\dragono\\vault\\u_123"
        safe_target = "C:\\Users\\User\\Desktop\\dragono\\vault\\u_123\\sessions\\test.session"
        unsafe_target = "C:\\Users\\User\\Desktop\\dragono\\vault\\u_123\\..\\..\\config.py"
        
        self.assertTrue(is_safe_path(base_dir, safe_target))
        self.assertFalse(is_safe_path(base_dir, unsafe_target))

if __name__ == '__main__':
    unittest.main()
