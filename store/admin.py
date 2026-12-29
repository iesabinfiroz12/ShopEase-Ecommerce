
from django.contrib import admin
from .models import Product, Order, OrderItem


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'price', 'category', 'stock')
    list_filter = ('category',)
    search_fields = ('name',)


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'customer_name',
        'email',
        'total_amount',
        'status',
        'created_at'
    )

    list_editable = ('status',)
    search_fields = ('customer_name', 'email')
    list_filter = ('created_at', 'status')
    inlines = [OrderItemInline]


admin.site.register(OrderItem)
