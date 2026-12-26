from django.contrib import admin
from .models import (
    Book, TranslationCache, Vocabulary, UserProfile, PlanRequest,
    ErrorLog, ReadingProgress, Bookmark, BookTag, BookTagAssignment, TranslationFeedback
)
from .plans import review


@admin.register(PlanRequest)
class PlanRequestAdmin(admin.ModelAdmin):
    list_display = ('user', 'plan', 'price_inr', 'status', 'requested_at', 'reviewed_by', 'expires_at')
    list_filter = ('status', 'plan')
    search_fields = ('user__username', 'user__email')
    list_select_related = ('user', 'reviewed_by')
    readonly_fields = [field.name for field in PlanRequest._meta.fields]
    actions = ['approve', 'reject']

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def _review(self, request, queryset, approve):
        count = sum(review(pk, request.user, approve)
                    for pk in queryset.filter(status='pending').values_list('pk', flat=True))
        self.message_user(request, f'{count} pending request(s) processed.')

    @admin.action(description='Approve selected requests for one month', permissions=['change'])
    def approve(self, request, queryset):
        self._review(request, queryset, True)

    @admin.action(description='Reject selected requests', permissions=['change'])
    def reject(self, request, queryset):
        self._review(request, queryset, False)


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'user', 'uploaded_at', 'cover_color')
    list_filter = ('uploaded_at', 'user')
    search_fields = ('title', 'user__username')
    ordering = ('-uploaded_at',)

    def save_model(self, request, obj, form, change):
        if obj.pdf_file and 'pdf_file' in form.changed_data:
            obj.size_bytes = obj.pdf_file.size
        super().save_model(request, obj, form, change)

@admin.register(TranslationCache)
class TranslationCacheAdmin(admin.ModelAdmin):
    list_display = ('id', 'book', 'page_number', 'language', 'summary_text')
    list_filter = ('language', 'book')
    search_fields = ('book__title', 'english_text', 'hindi_text')
    ordering = ('book', 'page_number')

@admin.register(TranslationFeedback)
class TranslationFeedbackAdmin(admin.ModelAdmin):
    list_display = ('book', 'page_number', 'language', 'rating', 'user', 'created_at')
    list_filter = ('language', 'rating', 'created_at')
    search_fields = ('book__title', 'user__username', 'comment')

@admin.register(Vocabulary)
class VocabularyAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'english_word', 'hindi_translation', 'saved_at')
    list_filter = ('saved_at', 'user')
    search_fields = ('english_word', 'hindi_translation', 'user__username')

@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'preferred_language', 'onboarded')
    list_filter = ('preferred_language', 'onboarded')
    search_fields = ('user__username', 'user__email')

@admin.register(ErrorLog)
class ErrorLogAdmin(admin.ModelAdmin):
    list_display = ('timestamp', 'action', 'user_info', 'error_message')
    list_filter = ('action', 'timestamp')
    search_fields = ('action', 'error_message', 'user_info')
    ordering = ('-timestamp',)

@admin.register(ReadingProgress)
class ReadingProgressAdmin(admin.ModelAdmin):
    list_display = ('user', 'book', 'current_page', 'total_pages', 'percent', 'last_read_at')
    list_filter = ('last_read_at', 'user')
    search_fields = ('user__username', 'book__title')

@admin.register(Bookmark)
class BookmarkAdmin(admin.ModelAdmin):
    list_display = ('user', 'book', 'page_number', 'note', 'created_at')
    list_filter = ('created_at', 'user')
    search_fields = ('user__username', 'book__title', 'note')

@admin.register(BookTag)
class BookTagAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'color', 'user')
    search_fields = ('name', 'user__username')

@admin.register(BookTagAssignment)
class BookTagAssignmentAdmin(admin.ModelAdmin):
    list_display = ('id', 'book', 'tag')
    search_fields = ('book__title', 'tag__name')
