package io.deskhelm.android;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Insets;
import android.graphics.Rect;
import android.os.Build;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.animation.PathInterpolator;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;

final class DrawerLayout extends FrameLayout {
    interface Actions {
        void prepareOpen();
        void setOpen(boolean open);
        void goBack();
        /** Opens the page to the right of the conversation, if there is one. */
        boolean canGoForward();
        void goForward();
    }

    private final Actions actions;
    private final int touchSlop;
    private final int flingSpeed;
    private final int systemEdge;
    private final int minimumBackFling;
    private final Rect bounds = new Rect();
    private ViewGroup conversation;
    private View conversationSurface;
    private ViewGroup drawer;
    private View scrim;
    private ViewGroup secondary;
    private boolean secondaryClosing;
    private float secondaryProgress;
    private ValueAnimator animator;
    private VelocityTracker velocity;
    private boolean drawerOpen;
    private boolean available;
    private boolean tracking;
    private boolean dragging;
    private boolean forward;
    private boolean backGesture;
    private float startX;
    private float startY;
    private float dragStart;
    private float progress;

    DrawerLayout(Context context, OperatorUi ui, Actions actions) {
        super(context);
        this.actions = actions;
        ViewConfiguration config = ViewConfiguration.get(context);
        touchSlop = config.getScaledTouchSlop();
        flingSpeed = Math.max(config.getScaledMinimumFlingVelocity(), ui.dp(450));
        systemEdge = ui.dp(32);
        minimumBackFling = ui.dp(48);
    }

    void surfaces(ViewGroup conversation, View conversationSurface, ViewGroup drawer, View scrim) {
        this.conversation = conversation;
        this.conversationSurface = conversationSurface;
        this.drawer = drawer;
        this.scrim = scrim;
        applyProgress(0);
        updateFocus();
    }

    void navigation(boolean available, boolean open) {
        if (this.available == available && drawerOpen == open) return;
        boolean returning = available && !this.available;
        this.available = available;
        drawerOpen = open;
        backGesture = false;
        resetTouch();
        if (!available || returning || !isLaidOut()) {
            if (secondary == null) stopAnimation();
            applyProgress(open ? 1 : 0);
        } else {
            applyProgress(progress);
            settle(open);
        }
        updateFocus();
    }

    void secondary(ViewGroup page, boolean enter) {
        if (page == secondary) return;
        stopAnimation();
        resetTouch();
        backGesture = false;
        secondaryClosing = false;
        secondary = page;
        if (page != null) {
            applySecondaryProgress(enter && OperatorUi.animationsEnabled() ? 1 : 0);
            settleSecondary(0, null);
        }
    }

    void dismissSecondary(Runnable complete) {
        if (secondary == null || secondaryClosing) return;
        secondaryClosing = true;
        backGesture = false;
        resetTouch();
        secondary.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        secondary.setDescendantFocusability(FOCUS_BLOCK_DESCENDANTS);
        settleSecondary(1, complete);
    }

    void backProgress(float backProgress) {
        if (secondaryClosing || (secondary == null && (!available || !drawerOpen))
                || !OperatorUi.animationsEnabled()) return;
        if (!backGesture) {
            resetTouch();
            stopAnimation();
            dragStart = secondary == null ? progress : secondaryProgress;
            backGesture = true;
        }
        if (secondary == null) applyProgress(dragStart * (1 - backProgress));
        else applySecondaryProgress(dragStart + (1 - dragStart) * backProgress);
    }

    void cancelBackProgress() {
        if (!backGesture && (secondary == null || secondaryClosing || secondaryProgress == 0)) return;
        backGesture = false;
        if (secondary == null) settle(drawerOpen);
        else settleSecondary(0, null);
    }

    private void applySecondaryProgress(float value) {
        secondaryProgress = Math.max(0, Math.min(1, value));
        secondary.setTranslationX(getWidth() * secondaryProgress);
    }

    private void settleSecondary(float target, Runnable complete) {
        stopAnimation();
        if (target == secondaryProgress || !OperatorUi.animationsEnabled()) {
            applySecondaryProgress(target);
            if (complete != null) complete.run();
            return;
        }
        ViewGroup page = secondary;
        animator = ValueAnimator.ofFloat(secondaryProgress, target);
        animator.setDuration(Math.round(120 + (target == 0 ? 160 : 110)
                * Math.abs(target - secondaryProgress)));
        animator.setInterpolator(new PathInterpolator(0.2f, 0f, 0f, 1f));
        animator.addUpdateListener(animation -> applySecondaryProgress((float) animation.getAnimatedValue()));
        animator.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator animation) {
                if (animator != animation || secondary != page) return;
                animator = null;
                if (complete != null) complete.run();
            }
        });
        animator.start();
    }

    @Override
    protected void onSizeChanged(int width, int height, int oldWidth, int oldHeight) {
        super.onSizeChanged(width, height, oldWidth, oldHeight);
        if (secondary != null) applySecondaryProgress(secondaryProgress);
    }

    private void updateFocus() {
        conversation.setImportantForAccessibility(available && !drawerOpen
                ? IMPORTANT_FOR_ACCESSIBILITY_AUTO : IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        conversation.setDescendantFocusability(available && !drawerOpen
                ? FOCUS_BEFORE_DESCENDANTS : FOCUS_BLOCK_DESCENDANTS);
        drawer.setImportantForAccessibility(available && drawerOpen
                ? IMPORTANT_FOR_ACCESSIBILITY_AUTO : IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        drawer.setDescendantFocusability(available && drawerOpen
                ? FOCUS_BEFORE_DESCENDANTS : FOCUS_BLOCK_DESCENDANTS);
    }

    private void applyProgress(float value) {
        progress = Math.max(0, Math.min(1, value));
        boolean visible = progress > 0 || drawerOpen;
        // INVISIBLE keeps the closed panel measured for the first gesture frame.
        drawer.setVisibility(visible ? VISIBLE : INVISIBLE);
        scrim.setVisibility(visible ? VISIBLE : INVISIBLE);
        if (visible) {
            drawer.setTranslationX(-drawer.getWidth() * (1 - progress));
            scrim.setAlpha(progress);
        }
    }

    private void settle(boolean open) {
        stopAnimation();
        float target = open ? 1 : 0;
        if (target == progress || !OperatorUi.animationsEnabled()) {
            applyProgress(target);
            return;
        }
        animator = ValueAnimator.ofFloat(progress, target);
        animator.setDuration(Math.round(120 + (open ? 150 : 90) * Math.abs(target - progress)));
        animator.setInterpolator(new PathInterpolator(0.2f, 0f, 0f, 1f));
        animator.addUpdateListener(animation -> applyProgress((float) animation.getAnimatedValue()));
        animator.start();
    }

    private void stopAnimation() {
        ValueAnimator running = animator;
        animator = null;
        if (running != null) running.cancel();
    }

    @Override
    protected void onDetachedFromWindow() {
        stopAnimation();
        resetTouch();
        super.onDetachedFromWindow();
    }

    @Override
    public boolean onInterceptTouchEvent(MotionEvent event) {
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                resetTouch();
                startX = event.getX();
                startY = event.getY();
                View surface = secondary != null ? secondary : drawerOpen ? drawer : conversationSurface;
                boolean onSurface = contains(surface, event.getRawX(), event.getRawY());
                tracking = (available || secondary != null) && !secondaryClosing && !backGesture
                        && onSurface && (secondary != null || outsideSystemEdges(startX))
                        && !ownsHorizontalGesture(surface, event.getRawX(), event.getRawY());
                if (tracking) {
                    velocity = VelocityTracker.obtain();
                    velocity.addMovement(event);
                }
                // Keep the uncovered part of the source page inert until Back commits.
                if (secondary != null) return secondaryClosing || backGesture || !onSurface;
                return !drawerOpen && progress > 0;
            case MotionEvent.ACTION_MOVE:
                if (!tracking) break;
                int direction = secondary == null && drawerOpen ? -1 : 1;
                float horizontal = (event.getX() - startX) * direction;
                float vertical = Math.abs(event.getY() - startY);
                if (secondary == null && !drawerOpen && -horizontal > touchSlop && -horizontal > 1.6f * vertical
                        && actions.canGoForward()) {
                    // The page slides in once the swipe is let go.
                    forward = true;
                    return true;
                }
                if ((vertical > touchSlop && vertical >= horizontal) || horizontal < -touchSlop) {
                    resetTouch();
                } else if (horizontal > touchSlop && horizontal > 1.6f * vertical) {
                    beginDrag(event);
                    return true;
                }
                break;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_POINTER_DOWN:
            case MotionEvent.ACTION_CANCEL:
                resetTouch();
                break;
            default:
                break;
        }
        return false;
    }

    private void beginDrag(MotionEvent event) {
        if (secondary == null && !drawerOpen) actions.prepareOpen();
        stopAnimation();
        dragStart = secondary == null ? progress : secondaryProgress;
        dragging = true;
        updateDrag(event);
    }

    private void updateDrag(MotionEvent event) {
        velocity.addMovement(event);
        if (!OperatorUi.animationsEnabled()) return;
        if (secondary == null) applyProgress(dragProgress(event));
        else applySecondaryProgress(dragProgress(event));
    }

    private float dragProgress(MotionEvent event) {
        float distance = event.getX() - startX;
        float beyondSlop = Math.max(0, Math.abs(distance) - touchSlop);
        int width = secondary == null ? drawer.getWidth() : getWidth();
        return dragStart + Math.copySign(beyondSlop, distance) / Math.max(1, width);
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (forward) {
            int action = event.getActionMasked();
            if (action == MotionEvent.ACTION_MOVE) return true;
            boolean open = action == MotionEvent.ACTION_UP && startX - event.getX() >= minimumBackFling;
            resetTouch();
            if (open) actions.goForward();
            return true;
        }
        if (!tracking && !dragging) {
            return secondary != null || (!drawerOpen && progress > 0) || super.onTouchEvent(event);
        }
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_MOVE:
                if (!dragging && onInterceptTouchEvent(event)) return true;
                if (dragging) updateDrag(event);
                break;
            case MotionEvent.ACTION_UP:
                if (dragging) {
                    updateDrag(event);
                    velocity.computeCurrentVelocity(1000);
                    float speed = velocity.getXVelocity();
                    float distance = event.getX() - startX;
                    int minimumDistance = secondary == null ? 2 * touchSlop : minimumBackFling;
                    boolean fling = Math.abs(speed) >= flingSpeed && Math.abs(distance) >= minimumDistance
                            && Math.abs(speed) > Math.abs(velocity.getYVelocity());
                    float released = dragProgress(event);
                    resetTouch();
                    if (secondary != null) {
                        boolean back = fling ? speed > 0 : released >= 0.35f;
                        if (back) actions.goBack();
                        else settleSecondary(0, null);
                    } else {
                        boolean open = fling ? speed > 0 : released >= 0.5f;
                        if (open != drawerOpen) actions.setOpen(open);
                        else settle(open);
                    }
                } else {
                    resetTouch();
                }
                break;
            case MotionEvent.ACTION_POINTER_DOWN:
            case MotionEvent.ACTION_CANCEL:
                if (dragging) {
                    if (secondary == null) settle(drawerOpen);
                    else settleSecondary(0, null);
                }
                resetTouch();
                break;
            default:
                break;
        }
        return true;
    }

    private void resetTouch() {
        tracking = false;
        dragging = false;
        forward = false;
        if (velocity != null) {
            velocity.recycle();
            velocity = null;
        }
    }

    private boolean outsideSystemEdges(float x) {
        WindowInsets windowInsets = getRootWindowInsets();
        if (Build.VERSION.SDK_INT >= 29 && windowInsets != null) {
            Insets gesture = windowInsets.getSystemGestureInsets();
            return x > Math.max(systemEdge, gesture.left) && x < getWidth() - Math.max(systemEdge, gesture.right);
        }
        return x > systemEdge && x < getWidth() - systemEdge;
    }

    private boolean contains(View view, float x, float y) {
        return view != null && view.isShown() && view.getGlobalVisibleRect(bounds)
                && bounds.contains((int) x, (int) y);
    }

    private boolean ownsHorizontalGesture(View view, float x, float y) {
        if (view instanceof EditText) return true;
        if (view instanceof HorizontalScrollView) {
            return view.canScrollHorizontally(-1) || view.canScrollHorizontally(1);
        }
        if (!(view instanceof ViewGroup)) return false;
        ViewGroup children = (ViewGroup) view;
        for (int index = children.getChildCount() - 1; index >= 0; index--) {
            View child = children.getChildAt(index);
            if (contains(child, x, y) && ownsHorizontalGesture(child, x, y)) return true;
        }
        return false;
    }
}
