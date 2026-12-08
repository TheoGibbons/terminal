// Copyright (c) Microsoft Corporation.
// Licensed under the MIT license.

#pragma once

// Works around a Windows bug that freezes the whole XAML side of the Terminal
// (tabs, drawer, typing) while the Win32 message loop and the terminal
// renderers keep running.
//
// CoreMessaging runs XAML's work on top of the thread's message loop. For work
// below Normal priority, which includes every XAML tick and so all layout,
// rendering and input handling, it asks the kernel for a wake-up message at
// input priority (NtUserScheduleDispatchNotification) and remembers that it
// asked. Twice, on Terminals that had run for hours, that wake-up never
// arrived. CoreMessaging then never asks again and the work queues up forever.
// Normal priority work uses another wake-up and keeps running, which is why
// the process looks alive.
//
// The watchdog runs off a plain Win32 timer, which needs nothing from
// CoreMessaging. Each tick it queues a Low priority item on the thread's
// DispatcherQueue. That item travels the lane that gets stuck. If the item is
// still waiting a few ticks later, the watchdog posts the missing wake-up
// itself.
class DispatchWatchdog
{
public:
    static constexpr UINT_PTR TimerId = 0xD15A;

    // Call once on the UI thread. The window must belong to this thread and
    // hand its WM_TIMER for TimerId to OnTimer().
    void Start(const HWND window) noexcept
    {
        try
        {
            _window = window;
            _state = std::make_shared<State>();
            _publishKicks();
            LOG_LAST_ERROR_IF(SetTimer(window, TimerId, TickMs, nullptr) == 0);
        }
        CATCH_LOG();
    }

    void OnTimer() noexcept
    {
        try
        {
            if (!_state)
            {
                return;
            }

            if (!_queue)
            {
                _queue = winrt::Windows::System::DispatcherQueue::GetForCurrentThread();
                if (!_queue)
                {
                    return;
                }
            }

            if (_state->pending)
            {
                // WM_TIMER is the lowest priority message there is. Getting
                // one after another while the item waits means the kernel has
                // no wake-up left to deliver for it.
                if (++_state->ticksPending >= StalledTicks)
                {
                    _state->ticksPending = 0;
                    _kick();
                }
                return;
            }

            // The item ran, but only seconds after it was queued: something
            // else, such as a CoreMessaging timer, drained the stuck lane by
            // chance. The lane is still stuck, so wake it properly.
            if (std::exchange(_state->ranLate, false))
            {
                _kick();
            }

            _state->pending = true;
            _state->ticksPending = 0;
            const auto queued = _queue.TryEnqueue(winrt::Windows::System::DispatcherQueuePriority::Low, [state = _state]() noexcept {
                state->ranLate = state->ticksPending >= LateTicks;
                state->pending = false;
            });
            if (!queued)
            {
                _state->pending = false;
            }
        }
        CATCH_LOG();
    }

private:
    // Only ever touched on the UI thread. Shared with the queued item, which
    // may outlive the watchdog.
    struct State
    {
        bool pending = false;
        bool ranLate = false;
        uint32_t ticksPending = 0;
    };

    static constexpr UINT TickMs = 1000;
    static constexpr uint32_t StalledTicks = 3;
    static constexpr uint32_t LateTicks = 2;

    // How CoreMessaging's UserAdapter::WindowProc reads its private message
    // on Windows 10.0.26100.x: wParam 5 with lParam N means "run the queue at
    // user priority N", and 3 is the input priority lane. Handling it clears
    // the "already asked for a wake-up" flag and drains the queue. Some other
    // values of wParam make CoreMessaging fail fast, so this is sent only to
    // the builds it was checked on.
    static constexpr UINT CoreMessagingDispatch = 0x0060;
    static constexpr WPARAM RunAtUserPriority = 5;
    static constexpr LPARAM InputPriority = 3;
    // The adapter's backup timer. Any build drains its queue on this, but it
    // leaves the flag set, so the lane stalls again on its next item.
    static constexpr WPARAM BackupTimerId = 1;

    void _kick() noexcept
    {
        const auto adapter = _findAdapterWindow();
        if (!adapter)
        {
            return;
        }

        if (_isCheckedCoreMessaging())
        {
            PostMessageW(adapter, CoreMessagingDispatch, RunAtUserPriority, InputPriority);
        }
        else
        {
            PostMessageW(adapter, WM_TIMER, BackupTimerId, 0);
        }

        _kicks++;
        _publishKicks();
    }

    // How often the watchdog had to step in, as a window property, so that a
    // script can read it from outside the process with GetPropW.
    void _publishKicks() const noexcept
    {
        SetPropW(_window, L"DispatchWatchdogKicks", reinterpret_cast<HANDLE>(_kicks));
    }

    // CoreMessaging's hidden window for the current thread.
    static HWND _findAdapterWindow() noexcept
    {
        const auto thread = GetCurrentThreadId();
        HWND window = nullptr;
        while ((window = FindWindowExW(HWND_MESSAGE, window, L"SystemUserAdapterWindowClass", nullptr)) != nullptr)
        {
            if (GetWindowThreadProcessId(window, nullptr) == thread)
            {
                return window;
            }
        }
        return nullptr;
    }

    static bool _isCheckedCoreMessaging() noexcept
    {
        const auto module = GetModuleHandleW(L"CoreMessaging.dll");
        const auto resource = module ? FindResourceW(module, MAKEINTRESOURCEW(VS_VERSION_INFO), RT_VERSION) : nullptr;
        const auto loaded = resource ? LoadResource(module, resource) : nullptr;
        const auto data = loaded ? static_cast<const uint8_t*>(LockResource(loaded)) : nullptr;
        // A version resource starts with three WORDs and the key
        // L"VS_VERSION_INFO", padded to 4 bytes. VS_FIXEDFILEINFO follows.
        constexpr size_t offset = 40;
        if (!data || SizeofResource(module, resource) < offset + sizeof(VS_FIXEDFILEINFO))
        {
            return false;
        }

        VS_FIXEDFILEINFO info{};
        memcpy(&info, data + offset, sizeof(info));
        return info.dwSignature == VS_FFI_SIGNATURE &&
               HIWORD(info.dwFileVersionMS) == 10 &&
               LOWORD(info.dwFileVersionMS) == 0 &&
               HIWORD(info.dwFileVersionLS) == 26100;
    }

    winrt::Windows::System::DispatcherQueue _queue{ nullptr };
    std::shared_ptr<State> _state;
    HWND _window = nullptr;
    uintptr_t _kicks = 0;
};
