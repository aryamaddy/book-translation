import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .hinglish import TranslationUnavailable, romanize_hindi, translate
from .models import Book, HinglishUsage, TranslationCache
from .views import _romanized_fallback


class HinglishProviderTests(SimpleTestCase):
    def test_story_and_math_use_separate_instructions(self):
        prompts = []

        def generate(prompt, payload):
            prompts.append(prompt)
            return json.dumps({'0': 'Woh ghar aayi.'})

        translate('She returned at noon.', [generate])
        translate('Prove that the triangle is right angled.', [generate])
        self.assertIn('storyteller', prompts[0])
        self.assertNotIn('polynomial', prompts[0])
        self.assertIn('polynomial', prompts[1])

    def test_only_retry_untranslated_lines_and_restore_notation(self):
        calls = []

        def partial(prompt, payload):
            calls.append(json.loads(payload))
            return json.dumps({'lines': {'0': 'Train chali gayi.', '2': 'Galat formula'}})

        def repair(prompt, payload):
            calls.append(json.loads(payload))
            return json.dumps({'2': 'Agar [[M0]] hai, toh wapas aao.'})

        result = translate('The train left.\n\nIf x = 3, turn back.', [partial, repair])
        self.assertEqual(set(calls[1]['lines']), {'2'})
        self.assertEqual(result, 'Train chali gayi.\n\nAgar x = 3 hai, toh wapas aao.')

    def test_offline_romanization_preserves_markers(self):
        self.assertEqual(romanize_hindi('मैं घर में हूँ। [[M9]]'), 'main ghar mein hoon. [[M9]]')
        with patch('reader.views._translate_chunks_hindi', return_value='वह घर गया।\nयह किताब है।'):
            result = translate('He went home.\nThis is a book.', [_romanized_fallback])
        self.assertEqual(result, 'woh ghar gaya.\nyeh kitaab hai.')

    def test_truncated_json_can_fall_back(self):
        result = translate('She was here.', [
            lambda *_: '{"0":',
            lambda *_: json.dumps({'0': 'Woh yahan thi.'}),
        ])
        self.assertEqual(result, 'Woh yahan thi.')

    def test_incomplete_page_never_succeeds(self):
        with self.assertRaises(TranslationUnavailable):
            translate('He was here.\nFind x = 2.', [lambda *_: '{"0":"Woh yahan tha."}'])

    def test_busy_provider_is_not_a_plan_limit(self):
        class Busy(Exception):
            status_code = 429

        def busy(*args):
            raise Busy

        with self.assertRaises(TranslationUnavailable) as error:
            translate('She was here.', [busy])
        self.assertEqual(error.exception.reason, 'busy')


class ReaderTranslationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('test-reader')
        self.client.force_login(self.user)
        self.book = Book.objects.create(user=self.user, title='Window', pdf_file='test.pdf')

    def post(self, book=None):
        return self.client.post(reverse('translate_page'), data=json.dumps({
            'language': 'hinglish', 'page_number': 15, 'book_id': (book or self.book).pk,
            'english_text': 'She was\x00 here.',
        }), content_type='application/json')

    @patch('reader.views._translate_to_hinglish', side_effect=TranslationUnavailable('busy'))
    def test_retriable_failure_does_not_use_allowance(self, generate):
        response = self.post()
        self.assertEqual(response.status_code, 503)
        self.assertTrue(response.json()['retryable'])
        self.assertFalse(HinglishUsage.objects.exists())
        self.assertFalse(TranslationCache.objects.exists())

    @patch('reader.summarizer.get_english_summary', return_value='Summary')
    @patch('reader.views._translate_to_hinglish', return_value='Woh yahan thi.')
    def test_read_again_and_rotate_do_not_spend_another_slot(self, generate, summary):
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.post().json()['hindi_text'], 'Woh yahan thi.')
        generate.assert_called_once_with('She was here.')
        self.assertEqual(HinglishUsage.objects.count(), 1)
        other = Book.objects.create(user=self.user, title='Second', pdf_file='other.pdf')
        response = self.post(other)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()['limit'], 'hinglish')
        self.assertEqual(generate.call_count, 1)
