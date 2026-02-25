import { useEffect, useRef, useState } from 'react'
import { Terminal, ChevronDown, ChevronUp, Cpu } from 'lucide-react'

export default function AgentLogs({ logs, isActive }) {
    const scrollRef = useRef(null)
    const [isCollapsed, setIsCollapsed] = useState(false)
    const [autoScroll, setAutoScroll] = useState(true)

    useEffect(() => {
        if (autoScroll && scrollRef.current) {
            scrollRef.current.scrollTop = scrollRef.current.scrollHeight
        }
    }, [logs, autoScroll])

    const handleScroll = () => {
        if (!scrollRef.current) return
        const { scrollTop, scrollHeight, clientHeight } = scrollRef.current
        const isAtBottom = scrollHeight - scrollTop - clientHeight < 50
        setAutoScroll(isAtBottom)
    }

    const colorize = (line) => {
        if (line.startsWith('🚀') || line.startsWith('📌')) return 'text-cyan-400'
        if (line.startsWith('✅')) return 'text-emerald-400'
        if (line.startsWith('❌')) return 'text-red-400'
        if (line.startsWith('⚠️')) return 'text-amber-400'
        if (line.startsWith('🔍') || line.startsWith('📋')) return 'text-blue-400'
        if (line.startsWith('📊') || line.startsWith('📦')) return 'text-violet-400'
        if (line.startsWith('🏁')) return 'text-emerald-400'
        if (line.startsWith('🤖')) return 'text-indigo-400'
        if (line.includes('═') || line.includes('━')) return 'text-gray-600'
        if (line.includes('Agent:') || line.includes('## Agent')) return 'text-amber-400'
        if (line.includes('Task:') || line.includes('## Task')) return 'text-sky-400'
        if (line.includes('Thought:') || line.includes('thinking')) return 'text-violet-400'
        if (line.includes('Action:')) return 'text-orange-400'
        if (line.includes('Result:') || line.includes('Output:')) return 'text-teal-400'
        return 'text-gray-300'
    }

    if (logs.length === 0 && !isActive) return null

    return (
        <div className="card overflow-hidden">
            {/* Header */}
            <div
                className="flex items-center justify-between px-6 py-4 cursor-pointer hover:bg-gray-50 transition-colors border-b border-gray-200"
                onClick={() => setIsCollapsed(!isCollapsed)}
            >
                <div className="flex items-center gap-3">
                    <Terminal className="w-5 h-5 text-indigo-500" />
                    <h3 className="text-base font-bold text-gray-900">Live Agent Logs</h3>
                    {isActive && (
                        <span className="flex items-center gap-1.5 text-sm text-emerald-600 font-medium">
                            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
                            Live
                        </span>
                    )}
                    <span className="text-sm text-gray-400">{logs.length} lines</span>
                </div>
                <div className="flex items-center gap-2">
                    {isActive && (
                        <Cpu className="w-4 h-4 text-indigo-400 spinner" />
                    )}
                    {isCollapsed ? (
                        <ChevronDown className="w-5 h-5 text-gray-400" />
                    ) : (
                        <ChevronUp className="w-5 h-5 text-gray-400" />
                    )}
                </div>
            </div>

            {/* Terminal Body */}
            {!isCollapsed && (
                <div
                    ref={scrollRef}
                    className="terminal mx-5 mb-5 mt-4 p-5"
                    onScroll={handleScroll}
                    style={{ maxHeight: '400px' }}
                >
                    {logs.length === 0 ? (
                        <div className="text-gray-500 text-center py-10">
                            <Cpu className="w-8 h-8 mx-auto mb-3 opacity-50" />
                            <p className="text-sm">Waiting for agent activity...</p>
                        </div>
                    ) : (
                        logs.map((line, i) => (
                            <div key={i} className={`terminal-line ${colorize(line)}`}>
                                <span className="text-gray-600 select-none mr-3 text-xs">
                                    {String(i + 1).padStart(3, ' ')}
                                </span>
                                {line}
                            </div>
                        ))
                    )}
                </div>
            )}
        </div>
    )
}
