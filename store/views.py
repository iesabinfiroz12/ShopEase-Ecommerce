
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import transaction
from django.db.models import Sum
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.decorators import login_required
from django.utils.http import url_has_allowed_host_and_scheme
from .models import Product, Order, OrderItem, WishlistItem, Review
from decimal import Decimal
from django.db.models import Avg, Count
from django.core.paginator import Paginator





# Home Page
def home(request):
    search_query = request.GET.get('search', '')
    selected_category = request.GET.get('category', '')
    sort_by = request.GET.get('sort', '')

    products = Product.objects.annotate(
        average_rating=Avg('reviews__rating'),
        review_count=Count('reviews')
    )

    if search_query:
        products = products.filter(name__icontains=search_query)

    if selected_category:
        products = products.filter(category=selected_category)

    if sort_by == 'price_low':
        products = products.order_by('price')
    elif sort_by == 'price_high':
        products = products.order_by('-price')
    elif sort_by == 'newest':
        products = products.order_by('-id')

    categories = Product.objects.values_list(
        'category', flat=True
    ).distinct()

    # Pagination: 8 products per page
    paginator = Paginator(products, 10)
    products = paginator.get_page(request.GET.get('page'))

    return render(request, 'store/home.html', {
        'products': products,
        'search_query': search_query,
        'categories': categories,
        'selected_category': selected_category,
        'sort_by': sort_by,
    })





# Product Details Page
def product_detail(request, product_id):

    product = get_object_or_404(
        Product.objects.prefetch_related('reviews__user'),
        id=product_id
    )

    user_review = None
    has_purchased = False

    if request.user.is_authenticated:

        user_review = Review.objects.filter(
            product=product,
            user=request.user
        ).first()

        has_purchased = OrderItem.objects.filter(
            order__user=request.user,
            order__status__in=[
                'Pending',
                'Processing',
                'Shipped',
                'Delivered'
            ],
            product=product
        ).exists()

    return render(request, 'store/product_detail.html', {
        'product': product,
        'user_review': user_review,
        'has_purchased': has_purchased
    })




# Add to Cart
def add_to_cart(request, product_id):
    product = get_object_or_404(Product, id=product_id)

    if request.method == 'POST':
        cart = request.session.get('cart', {})
        product_id = str(product_id)

        try:
            quantity = int(request.POST.get('quantity', 1))
        except (ValueError, TypeError):
            quantity = 0

        current_quantity = cart.get(product_id, 0)

        if quantity < 1:
            messages.error(request, 'Please select a valid quantity.')

        elif current_quantity + quantity > product.stock:
            messages.error(
                request,
                f'Only {product.stock - current_quantity} more item(s) available.'
            )

        else:
            cart[product_id] = current_quantity + quantity
            request.session['cart'] = cart
            messages.success(
                request,
                f'{quantity} item(s) added to cart successfully!'
            )

    # Stay on the page from which the form was submitted
    next_url = request.POST.get('next', '')

    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()}
    ):
        return redirect(next_url)

    return redirect('home')


    # Buy Now
@login_required(login_url='login')
def buy_now(request, product_id):

    if request.method == 'POST':

        product = get_object_or_404(Product, id=product_id)

        try:
            quantity = int(request.POST.get('quantity', 1))
        except (ValueError, TypeError):
            quantity = 0

        if quantity < 1:
            messages.error(request, 'Please select a valid quantity.')
            return redirect('product_detail', product_id=product.id)

        if quantity > product.stock:
            messages.error(request, 'Not enough stock available.')
            return redirect('product_detail', product_id=product.id)

        # Create a separate temporary cart for Buy Now
        request.session['buy_now_cart'] = {
            str(product.id): quantity
        }

        return redirect('checkout')

    return redirect('home')



# View Cart
def view_cart(request):
    cart = request.session.get('cart', {})
    cart_items = []
    total = 0

    for product_id, quantity in cart.items():
        product = get_object_or_404(Product, id=product_id)

        subtotal = product.price * quantity
        total += subtotal

        cart_items.append({
            'product': product,
            'quantity': quantity,
            'subtotal': subtotal
        })

    return render(request, 'store/cart.html', {
        'cart_items': cart_items,
        'total': total
    })


# Update Cart
def update_cart(request, product_id):
    if request.method == 'POST':
        cart = request.session.get('cart', {})
        product_id = str(product_id)

        if product_id in cart:
            quantity = int(request.POST.get('quantity', 1))
            product = get_object_or_404(Product, id=product_id)

            if 1 <= quantity <= product.stock:
                cart[product_id] = quantity
            elif quantity == 0:
                del cart[product_id]

            request.session['cart'] = cart

    return redirect('view_cart')


# Remove from Cart
def remove_from_cart(request, product_id):
    if request.method == 'POST':
        cart = request.session.get('cart', {})
        product_id = str(product_id)

        if product_id in cart:
            if cart[product_id] > 1:
                cart[product_id] -= 1
            else:
                del cart[product_id]

            request.session['cart'] = cart

    return redirect('view_cart')



@login_required(login_url='login')
def checkout(request):

    # Check whether the user came through Buy Now
    is_buy_now = bool(request.session.get('buy_now_cart'))

    if is_buy_now:
        cart = request.session.get('buy_now_cart', {})
    else:
        cart = request.session.get('cart', {})

    if not cart:
        messages.error(request, 'Your cart is empty!')
        return redirect('view_cart')

    cart_items = []
    total = Decimal('0.00')

    for product_id, quantity in cart.items():
        product = get_object_or_404(Product, id=product_id)

        subtotal = product.price * int(quantity)
        total += subtotal

        cart_items.append({
            'product': product,
            'quantity': int(quantity),
            'subtotal': subtotal
        })

    # Coupon rules
    coupon_rules = {
        'SAVE10': {
            'rate': Decimal('0.10'),
            'minimum': Decimal('1000.00')
        },
        'SAVE20': {
            'rate': Decimal('0.20'),
            'minimum': Decimal('2000.00')
        }
    }

    discount = Decimal('0.00')
    final_total = total
    coupon_code = request.session.get('coupon_code', '')

    # Check whether this user has already placed an order
    has_previous_orders = Order.objects.filter(
        user=request.user
    ).exists()

    # Remove coupon
    if request.method == 'POST' and 'remove_coupon' in request.POST:
        request.session.pop('coupon_code', None)
        messages.success(request, 'Coupon removed successfully!')
        return redirect('checkout')

    # Apply coupon
    if request.method == 'POST' and 'apply_coupon' in request.POST:

        entered_code = request.POST.get(
            'coupon_code', ''
        ).strip().upper()

        if entered_code not in coupon_rules:
            request.session.pop('coupon_code', None)
            messages.error(request, 'Invalid coupon code!')

        elif has_previous_orders:
            request.session.pop('coupon_code', None)
            messages.error(
                request,
                'Coupons are available only on your first order.'
            )

        elif total < coupon_rules[entered_code]['minimum']:
            request.session.pop('coupon_code', None)
            minimum = coupon_rules[entered_code]['minimum']
            messages.error(
                request,
                f'{entered_code} requires a minimum order of ₹{minimum}.'
            )

        else:
            request.session['coupon_code'] = entered_code
            messages.success(
                request,
                f'{entered_code} applied successfully!'
            )

        return redirect('checkout')

    # Validate any coupon already stored in the session
    if coupon_code:

        if has_previous_orders:
            request.session.pop('coupon_code', None)
            coupon_code = ''
            messages.error(
                request,
                'Coupons are available only on your first order.'
            )

        elif coupon_code not in coupon_rules:
            request.session.pop('coupon_code', None)
            coupon_code = ''

        elif total < coupon_rules[coupon_code]['minimum']:
            request.session.pop('coupon_code', None)
            coupon_code = ''
            messages.error(
                request,
                'Your order does not meet the minimum amount for this coupon.'
            )

    # Calculate discount
    if coupon_code:
        rate = coupon_rules[coupon_code]['rate']
        discount = (total * rate).quantize(Decimal('0.01'))
        final_total = total - discount

    # Place order
    if request.method == 'POST':

        customer_name = request.POST.get('customer_name')
        email = request.POST.get('email')
        phone = request.POST.get('phone')
        address = request.POST.get('address')

        with transaction.atomic():

            # Check stock again before placing the order
            for item in cart_items:
                product = Product.objects.select_for_update().get(
                    id=item['product'].id
                )

                if product.stock < item['quantity']:
                    messages.error(
                        request,
                        f'Not enough stock for {product.name}.'
                    )
                    return redirect('view_cart')

            # Recheck first-order coupon eligibility
            if coupon_code and Order.objects.filter(
                user=request.user
            ).exists():
                messages.error(
                    request,
                    'This coupon is available only on your first order.'
                )
                return redirect('checkout')

            order = Order.objects.create(
                user=request.user,
                customer_name=customer_name,
                email=email,
                phone=phone,
                address=address,
                total_amount=final_total
            )

            for item in cart_items:
                product = Product.objects.get(
                    id=item['product'].id
                )

                OrderItem.objects.create(
                    order=order,
                    product=product,
                    quantity=item['quantity'],
                    price=product.price
                )

                product.stock -= item['quantity']
                product.save()

        # Clear the correct cart
        if is_buy_now:
            request.session.pop('buy_now_cart', None)
        else:
            request.session['cart'] = {}

        # Clear coupon after successful order
        request.session.pop('coupon_code', None)

        return redirect('order_success', order_id=order.id)

    return render(request, 'store/checkout.html', {
        'cart_items': cart_items,
        'total': total,
        'discount': discount,
        'coupon_code': coupon_code,
        'final_total': final_total
    })




# Order Success
def order_success(request, order_id):
    order = get_object_or_404(Order, id=order_id)

    return render(request, 'store/order_success.html', {
        'order': order
    })


# User Registration
def register(request):
    if request.method == 'POST':
        form = UserCreationForm(request.POST)

        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, 'Account created successfully!')
            return redirect('home')

    else:
        form = UserCreationForm()

    return render(request, 'store/register.html', {
        'form': form
    })


# User Login
def user_login(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')

        user = authenticate(
            request,
            username=username,
            password=password
        )

        if user is not None:
            login(request, user)
            messages.success(request, 'Login successful!')
            return redirect('home')

        else:
            messages.error(request, 'Invalid username or password!')

    return render(request, 'store/login.html')


# User Logout
def user_logout(request):
    logout(request)
    messages.success(request, 'You have logged out successfully!')
    return redirect('home')


# Order History
@login_required(login_url='login')
def order_history(request):

    orders = Order.objects.filter(
        user=request.user
    ).order_by('-created_at')

    total_orders = orders.count()

    total_spent = Order.objects.filter(
        user=request.user
    ).exclude(
        status='Cancelled'
    ).aggregate(
        total=Sum('total_amount')
    )['total'] or 0

    return render(request, 'store/order_history.html', {
        'orders': orders,
        'total_orders': total_orders,
        'total_spent': total_spent,
    })


# Order Details
@login_required(login_url='login')
def order_detail(request, order_id):
    order = get_object_or_404(
        Order,
        id=order_id,
        user=request.user
    )

    order_items = order.items.all()

    for item in order_items:
        item.subtotal = item.price * item.quantity

    status_steps = {
        'Pending': 1,
        'Processing': 2,
        'Shipped': 3,
        'Delivered': 4
    }

    current_step = status_steps.get(order.status, 0)

    return render(request, 'store/order_detail.html', {
        'order': order,
        'order_items': order_items,
        'current_step': current_step
    })


# Cancel Order
@login_required(login_url='login')
def cancel_order(request, order_id):

    if request.method != 'POST':
        return redirect('order_detail', order_id=order_id)

    with transaction.atomic():

        order = get_object_or_404(
            Order.objects.select_for_update(),
            id=order_id,
            user=request.user
        )

        if order.status != 'Pending':
            messages.error(
                request,
                'Only pending orders can be cancelled!'
            )

        else:

            order_items = order.items.select_related('product').all()

            for item in order_items:

                if item.product:
                    item.product.stock += item.quantity
                    item.product.save(update_fields=['stock'])

            order.status = 'Cancelled'
            order.save(update_fields=['status'])

            messages.success(
                request,
                'Your order has been cancelled successfully!'
            )

    return redirect('order_detail', order_id=order_id)


# Add Product to Wishlist
@login_required(login_url='login')
def add_to_wishlist(request, product_id):

    product = get_object_or_404(Product, id=product_id)

    WishlistItem.objects.get_or_create(
        user=request.user,
        product=product
    )

    messages.success(request, 'Product added to your wishlist!')

    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER')

    if next_url:
        return redirect(next_url)

    return redirect('home')



# View Wishlist
@login_required(login_url='login')
def view_wishlist(request):

    wishlist_items = WishlistItem.objects.filter(
        user=request.user
    ).select_related('product')

    return render(request, 'store/wishlist.html', {
        'wishlist_items': wishlist_items
    })


# Remove Product from Wishlist
@login_required(login_url='login')
def remove_from_wishlist(request, wishlist_id):

    if request.method == 'POST':

        wishlist_item = get_object_or_404(
            WishlistItem,
            id=wishlist_id,
            user=request.user
        )

        wishlist_item.delete()

        messages.success(request, 'Product removed from wishlist!')

    return redirect('view_wishlist')


# Add Product Review

@login_required(login_url='login')
def add_review(request, product_id):

    product = get_object_or_404(Product, id=product_id)

    # Check whether the user has purchased this product
    has_purchased = OrderItem.objects.filter(
        order__user=request.user,
        order__status__in=[
            'Pending',
            'Processing',
            'Shipped',
            'Delivered'
        ],
        product=product
    ).exists()

    if not has_purchased:
        messages.error(
            request,
            'You can review only products you have purchased!'
        )
        return redirect('product_detail', product_id=product.id)

    if request.method == 'POST':

        rating = request.POST.get('rating')
        comment = request.POST.get('comment', '').strip()

        if not rating or not comment:
            messages.error(
                request,
                'Please provide a rating and review.'
            )
            return redirect('product_detail', product_id=product.id)

        try:
            rating = int(rating)
        except (ValueError, TypeError):
            messages.error(request, 'Invalid rating.')
            return redirect('product_detail', product_id=product.id)

        if rating < 1 or rating > 5:
            messages.error(
                request,
                'Rating must be between 1 and 5.'
            )
            return redirect('product_detail', product_id=product.id)

        Review.objects.update_or_create(
            user=request.user,
            product=product,
            defaults={
                'rating': rating,
                'comment': comment
            }
        )

        messages.success(
            request,
            'Your review was submitted successfully!'
        )

    return redirect('product_detail', product_id=product.id)



# Edit Product Review
@login_required(login_url='login')
def edit_review(request, review_id):

    review = get_object_or_404(
        Review,
        id=review_id,
        user=request.user
    )

    if request.method == 'POST':

        rating = request.POST.get('rating')
        comment = request.POST.get('comment', '').strip()

        if not rating or not comment:
            messages.error(request, 'Please fill in all fields.')

        else:
            try:
                rating = int(rating)
            except (ValueError, TypeError):
                rating = 0

            if rating < 1 or rating > 5:
                messages.error(request, 'Rating must be between 1 and 5.')

            else:
                review.rating = rating
                review.comment = comment
                review.save()

                messages.success(request, 'Review updated successfully!')

                return redirect(
                    'product_detail',
                    product_id=review.product.id
                )

    return render(request, 'store/edit_review.html', {
        'review': review
    })


# Delete Product Review
@login_required(login_url='login')
def delete_review(request, review_id):

    if request.method == 'POST':

        review = get_object_or_404(
            Review,
            id=review_id,
            user=request.user
        )

        product_id = review.product.id

        review.delete()

        messages.success(request, 'Review deleted successfully!')

        return redirect('product_detail', product_id=product_id)

    return redirect('home')
